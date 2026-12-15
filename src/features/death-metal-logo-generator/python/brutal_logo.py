"""
brutal_logo.py — デスメタルロゴ作成アプリ(Death Metal Logo Generator)の配信用モジュール。

brutal_logo_poc.py(試作)から生成に必要な部分だけを切り出したもの。ブラウザ内の Pyodide で動かす。
試作との違い:
  - scikit-image を使わない(Pyodide では networkx 経由で matplotlib まで読み込まれ、重いため)
      skeletonize   → numpy で実装した Zhang–Suen 細線化(scikit-image と同じ判定表)
      find_contours → mask_to_geometry を、行ごとの連続区間を長方形にして結合し、
                      その輪郭の辺の中点を結ぶ方法に置き換え
  - 確認用の描画(Canvas, stack)と __main__ を除いた
  - 入口は generate_svg()。ファイルに書かずに SVG の文字列を返す
  - 乱数を、輪郭の始点・頂点の順番・候補の数に左右されない形にした(_key_rng, _value_noise)。
    shapely(GEOS)の版で輪郭の始点や頂点の数が変わっても、同じ場所には同じ乱数が出る。
    そのため、同じシードでも試作とは形が変わる。パラメータ(荒れの強さ・波長など)は試作と同じ。
  - 頂点の間引き(simplify)を Douglas–Peucker + make_valid にした。トポロジーを保つ版は
    Pyodide の GEOS 3.12.1 で、同じ入力から毎回同じ結果を返さないことがあるため。

依存: numpy scipy shapely>=2 fonttools pillow
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points, unary_union
from shapely.prepared import prep

W = 1000.0  # 外形の幅。座標は x が -W/2..W/2、y は上が正


# ------------------------------------------------------------
# 位置や番号から作る乱数
# ------------------------------------------------------------
# 1 本の乱数列を順に引くと、輪郭の始点や頂点の数・候補の数が少し違うだけで、
# 以降の乱数がすべてずれる(shapely の版の違いで形が大きく変わる原因になる)。
# そこで、乱数を「何の乱数か(tag)」と「位置・番号(keys)」から作る。
_KEY_OFFSET = 1 << 20  # keys を負にしないためのずらし(SeedSequence は負の数を受け付けない)


def _key_rng(seed, tag, *keys):
    return np.random.default_rng([int(seed), tag] + [int(k) + _KEY_OFFSET for k in keys])


def _qpos(p, step=2.0):
    """位置を step 単位の格子に丸めた番号(版の違いによる小さなずれでは、普通は同じ番号になる)"""
    return int(math.floor(p[0] / step)), int(math.floor(p[1] / step))


_NOISE_N = 128  # 値ノイズの格子の大きさ。この周期で繰り返す(波長 14 なら 1792 単位で、外形より広い)
_t = np.linspace(0.0, 1.0, 100001)
_s = _t * _t * (3 - 2 * _t)
# 平面の格子点の値をなめらかに補間すると、場所の平均で分散が A^2 倍になる(A は 1 次元のぶん)。
# 以前の「輪郭に沿って一定間隔の値を線形補間」と同じ平均分散 2/3 になるように格子点の値を拡大する
_NOISE_GAIN = math.sqrt(2.0 / 3.0) / float(np.mean(_s ** 2 + (1 - _s) ** 2))
del _t, _s


def _value_noise(seed, pts, spacing):
    """シードから作る平面のなめらかなノイズ場(値ノイズ)の、pts での値"""
    g = np.random.default_rng([int(seed), 1]).normal(0.0, 1.0, (_NOISE_N, _NOISE_N)) * _NOISE_GAIN
    u = np.asarray(pts, float) / spacing
    i = np.floor(u)
    f = u - i
    f = f * f * (3 - 2 * f)
    ix, iy = i[:, 0].astype(np.int64) % _NOISE_N, i[:, 1].astype(np.int64) % _NOISE_N
    jx, jy = (ix + 1) % _NOISE_N, (iy + 1) % _NOISE_N
    fx, fy = f[:, 0], f[:, 1]
    a = g[iy, ix] * (1 - fx) + g[iy, jx] * fx
    b = g[jy, ix] * (1 - fx) + g[jy, jx] * fx
    return a * (1 - fy) + b * fy


def polygons_of(g):
    """どんなジオメトリからでも Polygon のリストを取り出す"""
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if hasattr(g, "geoms"):
        return [p for sub in g.geoms for p in polygons_of(sub)]
    return []


def clean(g):
    """自己交差などを直して Polygon / MultiPolygon にする"""
    g = shapely.make_valid(g)
    if isinstance(g, (Polygon, MultiPolygon)):
        return g
    return unary_union(polygons_of(g))


def simplify(g, tolerance):
    """頂点を間引く。トポロジーを保つ版(shapely の既定)は Pyodide の GEOS 3.12.1 で
    同じ入力から毎回同じ結果を返さないことがある(数十回に 1 回、頂点 1 個ほど違う)ので、
    頂点の並びだけで決まる Douglas–Peucker を使い、自己交差などは clean() で直す。"""
    return clean(shapely.simplify(g, tolerance, preserve_topology=False))


# ============================================================
# 1. 文字列 → ポリゴン
# ============================================================
class FlattenPen(BasePen):
    """グリフの輪郭(ベジェ曲線)を折れ線に近似して集めるペン"""

    def __init__(self, glyphset, steps=8):
        super().__init__(glyphset)
        self.steps = steps
        self.contours = []
        self._cur = []

    def _moveTo(self, p):
        self._cur = [p]

    def _lineTo(self, p):
        self._cur.append(p)

    def _curveToOne(self, p1, p2, p3):  # 3次ベジェ(OTF/CFF)
        p0 = self._cur[-1]
        for t in np.linspace(0, 1, self.steps + 1)[1:]:
            m = 1 - t
            self._cur.append((
                m**3 * p0[0] + 3 * m * m * t * p1[0] + 3 * m * t * t * p2[0] + t**3 * p3[0],
                m**3 * p0[1] + 3 * m * m * t * p1[1] + 3 * m * t * t * p2[1] + t**3 * p3[1],
            ))

    def _qCurveToOne(self, p1, p2):  # 2次ベジェ(TTF)
        p0 = self._cur[-1]
        for t in np.linspace(0, 1, self.steps + 1)[1:]:
            m = 1 - t
            self._cur.append((
                m * m * p0[0] + 2 * m * t * p1[0] + t * t * p2[0],
                m * m * p0[1] + 2 * m * t * p1[1] + t * t * p2[1],
            ))

    def _closePath(self):
        if len(self._cur) >= 3:
            self.contours.append(self._cur)
        self._cur = []

    _endPath = _closePath


def _signed_area(pts):
    a = np.asarray(pts)
    x, y = a[:, 0], a[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def contours_to_geometry(contours):
    """輪郭の向きで「外側」と「穴」を分け、外側の和 − 穴の和 を返す。
    一番大きい輪郭の向きを外側の向きとみなす(TTF と OTF で向きが逆なので)。"""
    if not contours:
        return Polygon()
    areas = [_signed_area(c) for c in contours]
    outer_sign = np.sign(areas[int(np.argmax(np.abs(areas)))])
    outers = [Polygon(c).buffer(0) for c, a in zip(contours, areas) if np.sign(a) == outer_sign]
    holes = [Polygon(c).buffer(0) for c, a in zip(contours, areas) if np.sign(a) != outer_sign]
    return unary_union(outers).difference(unary_union(holes))


def text_to_geometry(text, font_path, tracking=0.0, line_gap=0.0):
    """複数行の文字列をポリゴンにする。各行は同じ幅にそろえる(ロゴでよくある組み方)。
    tracking: 字間(em 単位)。負にすると文字が重なる
    line_gap: 行間(行の高さに対する比)。負にすると行が重なる"""
    font = TTFont(font_path)
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    hmtx = font["hmtx"]

    lines = []
    for line in text.split("\n"):
        x, parts = 0.0, []
        for ch in line:
            gname = cmap.get(ord(ch))
            if gname is None:  # フォントにない文字は飛ばす
                continue
            pen = FlattenPen(gs)
            gs[gname].draw(pen)
            g = contours_to_geometry(pen.contours)
            if not g.is_empty:
                parts.append(affinity.translate(g, x, 0))
            x += hmtx[gname][0] + tracking * upm
        if parts:
            lines.append(unary_union(parts))

    target_w = max(l.bounds[2] - l.bounds[0] for l in lines)
    placed, y = [], 0.0
    for l in lines:
        minx, miny, maxx, maxy = l.bounds
        s = min(target_w / (maxx - minx), 1.6)  # 短い行が巨大になりすぎないように
        l = affinity.scale(l, s, s, origin=(minx, maxy))
        minx, miny, maxx, maxy = l.bounds
        l = affinity.translate(l, -(minx + maxx) / 2, y - maxy)
        placed.append(l)
        y = l.bounds[1] - (maxy - miny) * line_gap
    return clean(unary_union(placed))


# ============================================================
# 2. 外形(エンベロープ)と、文字を外形に沿って歪める処理
# ============================================================
SHAPE_HEIGHT = {"wing": 600, "trapezoid": 560, "diamond": 680, "circle": 760}


def envelope_profile(kind, u, ornament=True):
    """u ∈ [-1, 1](左端〜右端)に対する、外形の上端と下端(およそ -1..1)"""
    a = np.abs(u)
    if kind == "wing":  # 蝙蝠の翼のような外形。中央に冠と下向きの尖り
        top = 0.50 + 0.50 * a**1.8
        bot = -(0.50 + 0.50 * a**1.8)
        if ornament:
            top = top + 0.30 * np.exp(-(u / 0.07) ** 2)
            bot = bot - 0.35 * np.exp(-(u / 0.05) ** 2)
    elif kind == "trapezoid":  # 台形(下が広い)
        top = 1 - 2 * np.clip((a - 0.6) / 0.4, 0, 1)
        bot = -np.ones_like(u)
    elif kind == "diamond":  # 菱形
        top = 1.0 - 0.9 * a
        bot = -top
    elif kind == "circle":  # 円(縦横比は SHAPE_HEIGHT で決まる)
        top = np.sqrt(np.clip(1 - u**2, 0, 1))
        bot = -top
    else:  # 長方形
        top = np.ones_like(u)
        bot = -top
    return top, bot


def envelope_polygon(kind, height):
    u = np.linspace(-1, 1, 401)
    top, bot = envelope_profile(kind, u)
    xs = u * W / 2
    pts = list(zip(xs, top * height / 2)) + list(zip(xs[::-1], bot[::-1] * height / 2))
    return Polygon(pts).buffer(0)


def warp_into_envelope(geom, kind, height, text_width=0.78, fill=0.55, warp=0.7):
    """文字の塊を外形の中央の帯に収める(エンベロープ変形)。
    text_width: 文字が占める横幅(外形の幅に対する比)
    fill: 文字が占める縦幅(その位置の外形の高さに対する比)
    warp: 0 = 長方形の帯のまま、1 = 外形に沿って最大限に歪める"""
    geom = shapely.segmentize(geom, 3.0)  # 曲げる前に頂点を細かくしておく
    minx, miny, maxx, maxy = geom.bounds
    half_w = text_width * W / 2
    nat_half_h = (maxy - miny) / (maxx - minx) * half_w  # 歪めない場合の高さの半分

    def f(c):
        u = (c[:, 0] - minx) / (maxx - minx) * 2 - 1
        v = (c[:, 1] - miny) / (maxy - miny)
        X = u * half_w
        top, bot = envelope_profile(kind, X / (W / 2), ornament=False)
        t = (1 - warp) * nat_half_h + warp * fill * top * height / 2
        b = (1 - warp) * -nat_half_h + warp * fill * bot * height / 2
        t = np.minimum(t, 0.85 * top * height / 2)  # 外形からはみ出さないように
        b = np.maximum(b, 0.85 * bot * height / 2)
        return np.column_stack([X, b + v * (t - b)])

    return clean(shapely.transform(geom, f))


# ============================================================
# 細線化(scikit-image の skeletonize の置き換え)
# ============================================================
# 8 近傍の並びごとに、消してよいかを引く表。0 = 消さない、1 = 前半のパスで消す、
# 2 = 後半のパスで消す、3 = どちらのパスでも消す。
# 表は scikit-image(BSD-3-Clause, Copyright (C) 2019, the scikit-image team)の
# skimage/morphology/_skeletonize_various_cy.pyx にある Zhang–Suen 法の表と同じ。
# 同じ表・同じ順序で処理するので、scikit-image の skeletonize(method="zhang")と同じ結果になる。
_ZS_LUT = np.array([
    0, 0, 0, 1, 0, 0, 1, 3, 0, 0, 3, 1, 1, 0, 1, 3, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 2, 0,
    3, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    2, 0, 0, 0, 3, 0, 2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0,
    3, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 3, 0, 2, 0, 0, 0, 3, 1, 0, 0, 1, 3, 0, 0, 0, 0,
    0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 1, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 3, 1, 3,
    0, 0, 1, 3, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    2, 3, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, 1, 0, 0, 0, 0, 2, 2, 0, 0,
    2, 0, 0, 0,
], dtype=np.uint8)
_ZS_DELETE = (np.isin(_ZS_LUT, (1, 3)), np.isin(_ZS_LUT, (2, 3)))  # 前半 / 後半のパスで消す並び


def skeletonize(mask):
    """2値画像の骨格(1 画素幅)を返す。各パスでは、パスの始めの画像を見て消す画素を
    いっせいに決め(並列処理)、消す画素がなくなるまで前半・後半のパスを繰り返す。"""
    img = np.zeros((mask.shape[0] + 2, mask.shape[1] + 2), np.uint8)
    img[1:-1, 1:-1] = mask
    # 近傍の重み: 左上 1, 上 2, 右上 4, 右 8, 右下 16, 下 32, 左下 64, 左 128
    offsets = ((-1, -1, 1), (-1, 0, 2), (-1, 1, 4), (0, 1, 8), (1, 1, 16), (1, 0, 32), (1, -1, 64), (0, -1, 128))
    H, Wd = img.shape
    removed = True
    while removed:
        removed = False
        for delete in _ZS_DELETE:
            code = np.zeros((H - 2, Wd - 2), np.int32)
            for dr, dc, wgt in offsets:
                code += wgt * img[1 + dr:H - 1 + dr, 1 + dc:Wd - 1 + dc]
            kill = (img[1:-1, 1:-1] == 1) & delete[code]
            if kill.any():
                img[1:-1, 1:-1][kill] = 0
                removed = True
    return img[1:-1, 1:-1].astype(bool)


# ============================================================
# 3. 骨格(スケルトン)から棘の出発点を決める
# ============================================================
@dataclass
class Raster:
    mask: np.ndarray
    x0: float
    y1: float
    scale: float

    def to_world(self, r, c):
        return np.array([self.x0 + c / self.scale, self.y1 - r / self.scale])


def rasterize(geom, scale=1.0, pad=4):
    minx, miny, maxx, maxy = geom.bounds
    x0, y1 = minx - pad, maxy + pad
    w = int((maxx - minx + 2 * pad) * scale) + 1
    h = int((maxy - miny + 2 * pad) * scale) + 1
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    to_px = lambda cs: [((x - x0) * scale, (y1 - y) * scale) for x, y in cs]
    for p in polygons_of(geom):
        d.polygon(to_px(p.exterior.coords), fill=1)
        for hole in p.interiors:
            d.polygon(to_px(hole.coords), fill=0)
    return Raster(np.array(img, dtype=bool), x0, y1, scale)


def rasterize_like(geom, R):
    """geom を、既存の Raster R と同じ位置・大きさ・縮尺の格子に描く"""
    h, w = R.mask.shape
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    to_px = lambda cs: [((x - R.x0) * R.scale, (R.y1 - y) * R.scale) for x, y in cs]
    for p in polygons_of(geom):
        d.polygon(to_px(p.exterior.coords), fill=1)
        for hole in p.interiors:
            d.polygon(to_px(hole.coords), fill=0)
    return np.array(img, dtype=bool)


@dataclass
class Seed:
    pos: np.ndarray  # 出発点(文字の内側)
    ang: float       # 伸びる向き(ラジアン)
    width: float     # 根元の太さ
    key: tuple = ()  # 乱数を作るための (種類, 位置や番号...)


def stroke_end_seeds(geom, trace=10):
    """骨格の端点 = ストロークの終わり。そこからストロークの向きに棘を伸ばす。
    根元は端点から trace ピクセル内側に置き、太さはそこでのストロークの太さにする。"""
    R = rasterize(geom)
    skel = skeletonize(R.mask)
    dist = ndimage.distance_transform_edt(R.mask)
    nb = ndimage.convolve(skel.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - skel
    ends = np.argwhere(skel & (nb == 1))
    H, Wd = skel.shape
    seeds = []
    for r, c in ends:
        path = [(int(r), int(c))]
        for _ in range(trace):  # 骨格を端点から内側へたどる
            cur, nxt = path[-1], None
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr, cc = cur[0] + dr, cur[1] + dc
                    if (dr or dc) and 0 <= rr < H and 0 <= cc < Wd and skel[rr, cc] and (rr, cc) not in path:
                        nxt = (rr, cc)
                        break
                if nxt:
                    break
            if nxt is None:
                break
            path.append(nxt)
        if len(path) < 5:
            continue
        tip, base = R.to_world(*path[0]), R.to_world(*path[-1])
        d = tip - base
        seeds.append(Seed(base, math.atan2(d[1], d[0]), 2 * dist[path[-1]] / R.scale))
    return seeds, skel, R, dist


def _face_samples(geom, spacing, seed):
    """上向き・下向きの縁の上の点と外向き法線を、縦の調べ線と外周(穴の縁は使わない)の交点として取り出す。
    調べ線は x = 0 について左右対称に置く(液だれと同じ方式)。輪郭を始点から一定間隔で
    たどる方式と違い、輪郭の始点や頂点の順番に左右されない。
    返す key = (何本目の線か(左は負), 上から何番目の交点か) は乱数を作るのに使う。"""
    minx, miny, maxx, maxy = geom.bounds
    pg = prep(geom)
    rings = np.array([p.exterior for p in polygons_of(geom)], dtype=object)
    outline = shapely.multilinestrings(list(rings))
    ks = range(int(max(abs(minx), abs(maxx)) / spacing) + 1)
    for k in ks:
        jit = _key_rng(seed, 20, k).uniform(-0.3, 0.3) * spacing
        for sgn in (-1, 1):
            x = sgn * ((k + 0.5) * spacing + jit)
            hit = LineString([(x, miny - 1), (x, maxy + 1)]).intersection(outline)
            ys = sorted({round(float(q.coords[0][1]), 9) for q in polygons_or_points(hit)}, reverse=True)
            for order, y in enumerate(ys):
                a = np.array([x, y])
                ring = rings[int(np.argmin(shapely.distance(rings, Point(a))))]  # 交点が乗っている輪
                s = ring.project(Point(a))
                p0 = np.array(ring.interpolate(s - 0.5).coords[0])
                p1 = np.array(ring.interpolate(s + 0.5).coords[0])
                t = (p1 - p0) / (np.linalg.norm(p1 - p0) + 1e-9)
                n = np.array([t[1], -t[0]])
                if pg.contains(Point(a + n * 1.5)):
                    n = -n
                yield a, n, (sgn * (k + 1), order)


def face_seeds(geom, spacing, seed, R, dist):
    """上向き・下向きの縁から縦に伸ばす棘(縦画を上下に延長する、ブルータルロゴの定番)"""
    seeds = []
    for a, n, key in _face_samples(geom, spacing, seed):
        if abs(n[1]) < 0.75:
            continue
        q = a - n * 4  # 少し内側でストロークの太さを測る
        r, c = int(round((R.y1 - q[1]) * R.scale)), int(round((q[0] - R.x0) * R.scale))
        if not (0 <= r < dist.shape[0] and 0 <= c < dist.shape[1]):
            continue
        h = _key_rng(seed, 21, *key)
        w = float(np.clip(2 * dist[r, c] / R.scale, 4, 24)) * h.uniform(0.35, 0.75)
        seeds.append(Seed(a - n * w * 0.6, math.atan2(n[1], n[0]) + h.normal(0, 0.12), w))
    return seeds


def wing_seeds(geom, env, n, seed, R, dist, min_gap=50):
    """外形の境界の左半分に目標点を置き、そこに一番近い文字の点から目標へ向かう棘を出す。
    外形の輪郭(シルエット)を棘の先端で描くための仕掛け。
    候補(外形の輪郭上の 240 点。外形は文字に依らず決まる)ごとに優先度の乱数を作り、
    条件を満たす候補のうち優先度の高い順に n 個選ぶ。候補が増減しても、ほかの候補の選ばれ方は変わらない。"""
    cand = []
    for i, s in enumerate(np.linspace(0, env.exterior.length, 240, endpoint=False)):
        q = env.exterior.interpolate(s)
        if q.x < -20 and geom.distance(q) > min_gap:
            cand.append((_key_rng(seed, 30, i).random(), i, np.array(q.coords[0])))
    if not cand:
        return []
    cand.sort(key=lambda c: c[0])
    seeds = []
    for _, i, tgt in cand[:n]:
        root = np.array(nearest_points(geom, Point(tgt))[0].coords[0])
        d = (tgt - root) / np.linalg.norm(tgt - root)
        q = root - d * 5
        r, c = int(round((R.y1 - q[1]) * R.scale)), int(round((q[0] - R.x0) * R.scale))
        w = 2 * dist[r, c] / R.scale if 0 <= r < dist.shape[0] and 0 <= c < dist.shape[1] else 8
        w = float(np.clip(w, 6, 26))
        s = Seed(root - d * w * 0.6, math.atan2(d[1], d[0]), w)
        s.target = tgt
        s.key = (31, i)
        seeds.append(s)
    return seeds


def roughen(geom, amp, wavelength, seed):
    """輪郭をなめらかなノイズで外向きの法線方向にずらし、手で削ったような荒れを付ける。
    ノイズは平面上の場(座標で決まる)から読むので、輪郭の始点や頂点の順番・数に左右されない。
    格子の間隔 = wavelength、平均の振れ幅は以前の「輪郭に沿ったノイズ」と同じにしてある。"""
    if amp <= 0:
        return geom

    def ring(coords):
        c = np.asarray(coords)[:-1]
        d = np.roll(c, -1, 0) - np.roll(c, 1, 0)
        d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
        nrm = np.column_stack([d[:, 1], -d[:, 0]])  # 外周は反時計回り・穴は時計回りにしてあるので、常に外向き
        c2 = c + nrm * (amp * _value_noise(seed, c, wavelength))[:, None]
        return np.vstack([c2, c2[:1]])

    polys = [Polygon(ring(p.exterior.coords), [ring(h.coords) for h in p.interiors])
             for p in (orient(q, 1.0) for q in polygons_of(shapely.segmentize(geom, 2.0)))]
    return clean(unary_union([clean(p) for p in polys]))


# ------------------------------------------------------------
# 字形の変形: 横画を細める(文字に穴は開けない)
# ------------------------------------------------------------
def mask_to_geometry(mask, R):
    """2値画像をポリゴンに戻す(scikit-image の find_contours を使わない版)。
    1. 行ごとの連続区間を長方形にし(上下の行で同じ区間はまとめる)、結合する。
       画素 (r, c) は c-0.5..c+0.5、r-0.5..r+0.5 の正方形なので、輪郭は画素の縁をたどる階段になる。
    2. 階段の 1 画素ぶんの辺ごとに中点を取り、それを順に結ぶ。この中点は、隣り合う内側と外側の
       画素の中心どうしの中間であり、find_contours がレベル 0.5 で引く輪郭の頂点と同じ位置になる
       (斜めにだけ接する画素は、find_contours の既定と同じく別々の形になる)。
    元の版と同じく、面積 2 以下の島と穴は捨て(穴は埋める)、最後に simplify(0.4) をかける(Douglas–Peucker)。"""
    m = np.asarray(mask, dtype=bool)
    h, w = m.shape
    padded = np.zeros((h, w + 2), np.int8)
    padded[:, 1:-1] = m
    diff = np.diff(padded, axis=1)
    rows_s, cols_s = np.nonzero(diff == 1)   # 区間の始まり(この列から)
    _, cols_e = np.nonzero(diff == -1)       # 区間の終わり(この列の手前まで)
    by_row = {}
    for r, c0, c1 in zip(rows_s.tolist(), cols_s.tolist(), cols_e.tolist()):
        by_row.setdefault(r, []).append((c0, c1))
    boxes, open_runs = [], {}  # open_runs: (c0, c1) -> 前の行から続いている区間の始まりの行
    for r in range(h + 1):
        runs = set(by_row.get(r, ()))
        for key in sorted(open_runs):
            if key not in runs:
                boxes.append((key[0], key[1], open_runs.pop(key), r))
        for key in sorted(runs):
            if key not in open_runs:
                open_runs[key] = r
    if not boxes:
        return Polygon()
    b = np.array(boxes, dtype=float)  # 画素の座標(列, 行)。c1 と r1 は含まない
    stairs = shapely.union_all(shapely.box(b[:, 0] - 0.5, b[:, 2] - 0.5, b[:, 1] - 0.5, b[:, 3] - 0.5))

    def midpoints(ring):
        c = np.asarray(shapely.segmentize(ring, 1.0).coords)  # 頂点は半整数なので、辺の長さはちょうど 1 になる
        mid = (c[:-1] + c[1:]) / 2
        return np.column_stack([R.x0 + mid[:, 0] / R.scale, R.y1 - mid[:, 1] / R.scale])

    parts = []
    for p in polygons_of(stairs):
        outer = Polygon(midpoints(p.exterior)).buffer(0)
        if outer.area <= 2:
            continue
        holes = [Polygon(midpoints(hole)).buffer(0) for hole in p.interiors]
        holes = [hole for hole in holes if hole.area > 2]
        parts.append(outer.difference(unary_union(holes)) if holes else outer)
    return simplify(unary_union(parts), 0.4)


def thin_horizontals(geom, amount, min_tall=26):
    """横画を上下から削って細くする。縦に min_tall 以上続く部分(縦画)はそのまま残す"""
    if amount <= 0:
        return geom
    R = rasterize(geom, scale=1.0, pad=4)
    m = R.mask
    vert = ndimage.binary_opening(m, structure=np.ones((min_tall, 1), bool))  # 縦画
    bars = m & ~vert                                                          # 横画と曲線の上下
    bars = ndimage.binary_erosion(bars, structure=np.ones((2 * amount + 1, 1), bool))
    return mask_to_geometry(vert | bars, R)


# ============================================================
# 4. 棘を伸ばす
# ============================================================
class Params:
    """ブルータル度(0..1)ひとつから、各処理のパラメータを決める"""

    def __init__(self, brutality=0.5, step=5.0):
        b = self.brutality = float(np.clip(brutality, 0, 1))
        lerp = lambda lo, hi: lo + (hi - lo) * b
        self.step = step
        self.spike_ratio = lerp(0.30, 0.85)    # 端点のうち棘にする割合
        self.reach = lerp(0.40, 0.95)          # 外形までの距離に対する棘の長さ
        self.inward = lerp(0.05, 0.50)         # 内向きの棘の長さの係数
        self.radial = 0.35                     # 外側へ向ける強さ
        self.jitter = lerp(0.015, 0.06)        # 進む向きのゆらぎ
        self.curl = lerp(0.01, 0.09)           # 先端の巻き(1歩あたりの最大回転)
        self.branch_p = lerp(0.0, 0.05)        # 1歩ごとの枝分かれ確率
        self.max_depth = 1 if b < 0.4 else 2   # 枝の深さ
        self.taper = 1.1                       # 先細りの指数
        self.face_spacing = lerp(90, 26)       # 上下の縁から出す棘の間隔
        self.n_wing = int(lerp(3, 12))         # 外形の輪郭へ向かう棘の本数(左半分)
        self.wing_reach = lerp(0.6, 1.15)      # その棘の長さ(目標点までの距離に対する比)
        self.attract = 0.12                    # 目標点へ引き寄せる強さ
        self.rough = lerp(0.0, 1.6)            # 文字の輪郭の荒れ
        self.close_r = lerp(0.5, 2.0)          # 隙間を埋める半径
        self.gap = lerp(7.0, 3.5)              # 棘同士が保つ最小のすき間(衝突回避)
        self.cross = 0.7 * max(0.0, (b - 0.6) / 0.4)  # 文字を横切ってよい棘の割合(0.6 を超えてから増える)
        self.tracking = lerp(-0.02, -0.09)     # 字間(負 = 重なる)
        self.line_gap = lerp(0.04, -0.10)      # 行間(負 = 重なる)
        self.warp = lerp(0.35, 0.95)           # 外形に沿って歪める強さ
        # --- 案1: 流れの場(棘の巻く向きを揃える) ---
        self.flow = True                       # False で以前のランダムな巻き方に戻る
        self.curl_cap = 2.4                    # 巻きの合計の上限(ラジアン)。輪を描くのを防ぐ
        self.claw = 0.8                        # 下側の棘ほど強く巻く(爪のように内側へ)
        self.flow_curl = 1.8                   # 流れの場のときの巻きの倍率
        self.flow_jitter = 0.5                 # 流れの場のときのゆらぎの倍率(なめらかな曲線にする)
        # --- 枝の形: 根元が太く、節くれだち、先端だけ急に尖る ---
        self.gnarly = True                     # False で以前の枝の形に戻る
        self.aspect = lerp(16, 14)             # 長さ / 根元の太さ の上限(細長すぎる枝を作らない)
        self.w_cap = 22.0                      # 根元の太さの上限
        self.thicken = 1.4                     # 細長すぎる棘の根元を太くしてよい倍率(超える分は短くする)
        self.thicken_wing = 3.0                # 外形の輪郭を描く棘(長い脚)はここまで太くしてよい
        self.cross_width = 0.5                 # 文字を横切る棘・内向きの棘の太さの倍率
        self.face_root = 0.4                   # 縁から出る棘の根元の太さの上限(縁の棘の間隔に対する比)
        self.body_taper = 0.55                 # 根元から先端の手前までに細くなる割合
        self.flare = lerp(0.3, 0.6)            # 付け根の膨らみ
        self.tip_slope = 0.2                   # 先端の尖り方(先端からの距離 1 あたりの太さ)
        self.w_min = 2.5                       # 先端以外の最小の太さ
        self.knots = lerp(0.3, 1.2)            # 長さ 80 あたりの節の数
        self.thorns = float(np.clip((b - 0.5) / 0.5, 0, 1))  # 長さ 50 あたりの小さな棘の数(0.5 を超えてから)
        # --- 字形の変形: 横画を細める(0.5 を超えてから効く) ---
        hb = float(np.clip((b - 0.5) / 0.5, 0, 1))
        self.thin_bars = True                  # False で横画を細めない
        self.thin_h = int(round(4 * hb))       # 横画を上下から削る量(ピクセル)


def stroke_polygon(spine, widths):
    """中心線(spine)と各点の太さから、先細りの帯ポリゴンを作る"""
    d = np.gradient(spine, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    nrm = np.column_stack([-d[:, 1], d[:, 0]])
    left = spine + nrm * (widths[:, None] / 2)
    right = spine - nrm * (widths[:, None] / 2)
    return clean(Polygon(np.vstack([left, right[::-1]])))


class Occupancy:
    """どこが既に埋まっているかを持つ格子(1 単位 = 1 マス)。
    値 0 = 空き、-1 = 文字、正の数 = その番号の棘(左右の対になる棘は同じ番号)。
    棘を1本伸ばし終えるたびに、その棘の周り(太さ/2 + すき間)を書き込む。
    対称モードでは鏡映しの位置にも書き込むので、左右の棘が同じ状況で伸びる。"""

    def __init__(self, envelope, text_geom, symmetric):
        minx, miny, maxx, maxy = envelope.bounds
        self.x0, self.y1 = math.floor(minx) - 2, math.ceil(maxy) + 2
        h, w = int(maxy - miny) + 5, int(maxx - minx) + 5
        self.grid = np.zeros((h, w), np.int32)
        if symmetric:
            # 文字は左右非対称なので、鏡映しの文字も「文字」として書き込む。
            # こうすると左右の棘が同じ条件で伸びるので、対称性が崩れにくい
            text_geom = unary_union([text_geom, affinity.scale(text_geom, -1, 1, origin=(0, 0))])
        R = rasterize(text_geom, scale=1.0, pad=0)
        r0, c0 = int(round(self.y1 - R.y1)), int(round(R.x0 - self.x0))
        hh, ww = R.mask.shape
        hh, ww = min(hh, h - r0), min(ww, w - c0)
        self.grid[r0:r0 + hh, c0:c0 + ww][R.mask[:hh, :ww]] = -1
        self.symmetric = symmetric
        self.text = text_geom  # 「文字」として書き込んだ形(対称モードでは鏡映しも含む)

    def cell(self, p):
        r, c = int(round(self.y1 - p[1])), int(round(p[0] - self.x0))
        if 0 <= r < self.grid.shape[0] and 0 <= c < self.grid.shape[1]:
            return self.grid[r, c]
        return 0

    def _stamp(self, p, rad, pid):
        r, c = self.y1 - p[1], p[0] - self.x0
        r0, r1 = max(int(r - rad), 0), min(int(r + rad) + 1, self.grid.shape[0])
        c0, c1 = max(int(c - rad), 0), min(int(c + rad) + 1, self.grid.shape[1])
        if r0 >= r1 or c0 >= c1:
            return
        rr, cc = np.ogrid[r0:r1, c0:c1]
        disk = (rr - r) ** 2 + (cc - c) ** 2 <= rad * rad
        sub = self.grid[r0:r1, c0:c1]
        sub[disk & (sub == 0)] = pid  # 文字や先に置いた棘は上書きしない

    def mark(self, spine, widths, pid, gap, mirror=True):
        for p, w in zip(spine, widths):
            self._stamp(p, w / 2 + gap, pid)
            if self.symmetric and mirror:
                self._stamp((-p[0], p[1]), w / 2 + gap, pid)

    def block(self, geom, value=-2):
        """geom の内側の空きマスに value を書き込む(-2 = 棘を入れない領域)"""
        if geom.is_empty:
            return
        R = rasterize(geom, scale=1.0, pad=0)
        r0, c0 = int(round(self.y1 - R.y1)), int(round(R.x0 - self.x0))
        h, w = self.grid.shape
        ra, ca = max(r0, 0), max(c0, 0)
        sub = self.grid[ra:min(r0 + R.mask.shape[0], h), ca:min(c0 + R.mask.shape[1], w)]
        mask = R.mask[ra - r0:ra - r0 + sub.shape[0], ca - c0:ca - c0 + sub.shape[1]]
        sub[mask & (sub == 0)] = value


class Grower:
    def __init__(self, envelope, P, occ=None):
        self.inner = prep(envelope.buffer(-3))
        self.boundary = envelope.exterior
        self.half_h = (envelope.bounds[3] - envelope.bounds[1]) / 2
        self.P = P
        self.occ = occ
        self.trace = None        # リストを入れると、伸ばした棘の (中心線, 太さ) を記録する
        self.trace_extra = None  # リストを入れると、幹に付けた小さな棘のポリゴンを記録する

    def free(self, q, pid, left_text):
        """q に進んでよいか: 外形の内側で、ほかの棘に近すぎず、
        (一度文字の外に出た棘なら)文字にも戻らない"""
        if not self.inner.contains(Point(q)):
            return False
        if self.occ is None:
            return True
        v = self.occ.cell(q)
        if v == -2:
            return False  # 棘を入れない領域(文字の穴や開口部)
        if v == -1:
            return not left_text
        return v == 0 or v == pid

    def gnarly_widths(self, s, w0, knots, branches):
        """枝の太さ: 根元が太く(付け根は膨らむ)、途中に節があり、先端の手前で急に尖る。
        枝分かれではパイプモデル(分かれる前の太さ² = 分かれた後の2本の太さ²の和)で、
        枝を出した後の親を細くする。返り値は (各点の太さ, 枝分かれ点ごとの枝の根元の太さ)"""
        P = self.P
        L = s[-1]
        w = w0 * (1 - P.body_taper * s / L)                                # ゆるやかに細くなる胴
        w = w * (1 + P.flare * np.exp(-s / (1.2 * w0)))                    # 付け根の膨らみ
        for ku, amp, _ in (knots if getattr(P, "knot_bulge", True) else ()):
            w = w * (1 + amp * np.exp(-((s - ku * L) / (0.9 * w0)) ** 2))   # 節
        child = {}
        for idx, _, _, r in branches:
            if idx >= len(s) - 2:
                continue
            child[idx] = w[idx] * r
            step = 1 / (1 + np.exp(-(s - s[idx]) / (0.4 * w0)))            # 枝分かれ点の前後でなめらかに
            w = w * (1 - (1 - math.sqrt(1 - r * r)) * step)                 # 枝を出した後の親は細くなる
            w = w * (1 + 0.35 * np.exp(-((s - s[idx]) / (0.8 * w0)) ** 2))  # 枝分かれの所は節になる
        w = np.minimum(w, P.w_cap)                                         # 付け根や節が太くなりすぎないように
        w = np.maximum(w, P.w_min)                                         # 途中が細くなりすぎないように
        w = np.minimum(w, P.tip_slope * (L - s))                           # 先端だけ急に尖らせる
        return w, child

    def thorn_polygons(self, spine, widths, thorns, sgn):
        """幹の途中に小さな棘(バラの棘のように先端側へ傾いた三角形)を付ける"""
        out, n = [], len(spine)
        for u, side, ln, a in thorns:
            j = int(u * (n - 1))
            w = widths[j]
            if w < 3.0:
                continue
            d = spine[min(j + 1, n - 1)] - spine[max(j - 1, 0)]
            d = d / (np.linalg.norm(d) + 1e-9)
            nrm = np.array([-d[1], d[0]]) * side * sgn
            base = spine[j] + nrm * w * 0.35
            tip = base + (math.cos(a) * d + math.sin(a) * nrm) * ln * w
            out.append(clean(Polygon([base - d * w * 0.45, tip, base + d * w * 0.45, base - nrm * w * 0.3])))
        return out

    def room(self, p, ang):
        """p から ang の向きに、外形の境界までどれだけ空いているか"""
        far = p + 3000 * np.array([math.cos(ang), math.sin(ang)])
        hit = LineString([p, far]).intersection(self.boundary)
        pts = [np.array(q.coords[0]) for q in polygons_or_points(hit)]
        return min((np.linalg.norm(q - p) for q in pts), default=0.0)

    def grow(self, pos, ang, width, length, rng, sgn=1, depth=0, target=None, pid=0, twin=True, cross=False,
             curl_scale=1.0, thicken=None):
        """棘を1本(と枝)伸ばして、ポリゴンのリストを返す。
        sgn=-1 にすると曲がり方が左右反転する(左右対称にするときに使う)。
        target を渡すと、根元側ほど強くその点へ引き寄せる(先端は自由に巻く)。
        pid は衝突判定用の番号。同じ番号の棘(自分・枝・左右の対)にはぶつからない。
        twin=False は左右の対がない棘(垂れ)。鏡映しの位置には書き込まない。
        cross=True の棘は文字の上を横切ってよい(ほかの棘は避ける)。
        curl_scale: 巻きの強さの倍率
        thicken: 細長すぎるときに根元を何倍まで太くしてよいか(None なら P.thicken)"""
        P = self.P
        thicken = P.thicken if thicken is None else thicken
        if P.gnarly:
            # 細長すぎる枝を作らない: 長さが「根元の太さ × aspect」を超えるなら、
            # 幹(depth=0)は根元を thicken 倍まで太くし、それでも足りなければ(枝は常に)短くする
            if depth == 0:
                need = length / P.aspect
                width = float(min(max(width, need), width * thicken, P.w_cap))
            length = min(length, P.aspect * width)
            # 節と小さな棘は、伸ばす前に乱数を引いておく(左右の対で同じ位置に出るように)
            n_knots = rng.poisson(P.knots * length / 80)
            knots = list(zip(rng.uniform(0.12, 0.85, n_knots), rng.uniform(0.15, 0.4, n_knots),
                             rng.normal(0, 0.18, n_knots)))           # (位置, 膨らみ, 折れ曲がり)
            n_thorns = rng.poisson(P.thorns * length / 50)
            thorns = list(zip(rng.uniform(0.15, 0.8, n_thorns), rng.choice([-1, 1], n_thorns),
                              rng.uniform(2.0, 3.5, n_thorns), rng.uniform(0.5, 0.9, n_thorns)))  # (位置, 側, 長さ, 角度)
        n = max(3, int(length / P.step))
        kink_at = {int(u * n): k for u, _, k in knots} if P.gnarly else {}
        pts = [np.asarray(pos, float)]
        random_sign = 1 if rng.random() < 0.5 else -1
        curl = rng.uniform(0.3, 1.0) * P.curl * curl_scale
        if P.flow:
            # 流れの場: 左側の棘は反時計回り、右側は時計回りに巻く。
            # 上へ伸びる棘は外へ反り、横へ伸びる棘は垂れ下がり、下へ伸びる棘は内側へ巻く(爪)
            curl_sign = 1 if pos[0] <= 0 else -1
            low = float(np.clip(-pos[1] / self.half_h, 0, 1))  # 外形の下半分ほど 1 に近い
            curl *= P.flow_curl * (1 + P.claw * low)
        else:
            curl_sign = sgn * random_sign  # 以前の方式: 巻く向きは棘ごとにランダム
        turned = 0.0
        wander, branches, bends = 0.0, [], 0
        left_text = self.occ is not None and self.occ.cell(pts[0]) != -1
        for i in range(n):
            t = i / n
            jit = P.jitter * (P.flow_jitter if P.flow else 1.0)
            wander = 0.7 * wander + sgn * rng.normal(0, jit)       # 持続するゆらぎ
            dc = curl * t**2                                       # 先端ほど強く巻く
            if P.flow:
                dc = min(dc, max(P.curl_cap - turned, 0.0))        # 巻きすぎて輪にならないように
                turned += dc
            ang += wander + curl_sign * dc
            if i in kink_at:
                ang += sgn * kink_at[i]  # 節のところで少し折れ曲がる
            if target is not None:
                ta = math.atan2(target[1] - pts[-1][1], target[0] - pts[-1][0])
                ang += P.attract * (1 - t) * ((ta - ang + math.pi) % (2 * math.pi) - math.pi)
            nxt = pts[-1] + P.step * np.array([math.cos(ang), math.sin(ang)])
            if not self.free(nxt, pid, left_text and not cross):
                # はみ出す・ぶつかる → 巻く向きを優先して少しずつ曲げ、空いている向きを探す
                for da in (0.3, -0.3, 0.6, -0.6, 1.0, -1.0):
                    a2 = ang + curl_sign * da
                    cand = pts[-1] + P.step * np.array([math.cos(a2), math.sin(a2)])
                    if self.free(cand, pid, left_text and not cross):
                        ang, nxt = a2, cand
                        break
                else:
                    break  # どちらにも曲がれない → ここで止める(先端は後で尖らせる)
                bends += 1
                if bends > 4:
                    break  # 境界に沿って這い続けると直線が目立つので、数回で止める
            pts.append(nxt)
            if self.occ is not None and not left_text and self.occ.cell(nxt) != -1:
                left_text = True  # 文字の外に出た。以後は文字に戻ったら止める
            if depth < P.max_depth and 0.15 < t < 0.75 and rng.random() < P.branch_p:
                side = sgn * (1 if rng.random() < 0.5 else -1)
                branches.append((len(pts) - 1, ang + side * rng.uniform(0.35, 0.9),
                                 (n - i) * P.step * rng.uniform(0.35, 0.7),
                                 rng.uniform(0.55, 0.75) if P.gnarly else 0.75))  # 枝の太さ / 親の太さ
        spine = np.array(pts)
        if len(spine) < 3:
            return []
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(spine, axis=0), axis=1))])
        child_w = {}
        if P.gnarly:
            widths, child_w = self.gnarly_widths(s, width, knots, branches)
        else:
            widths = width * (1 - s / s[-1]) ** P.taper  # 以前の方式: 根元から先端までほぼ一直線に細くなる
        if self.occ is not None:
            self.occ.mark(spine, widths, pid, P.gap, mirror=twin)
        polys = [stroke_polygon(spine, widths)]
        if self.trace is not None:
            self.trace.append((spine, widths))
        if P.gnarly:
            extra = self.thorn_polygons(spine, widths, thorns, sgn)
            if self.trace_extra is not None:
                self.trace_extra += extra
            polys += extra
        for idx, a, L, r in branches:
            if idx < len(spine) - 2:
                cw = child_w.get(idx, widths[idx] * r)
                polys += self.grow(spine[idx], a, cw, L, rng, sgn, depth + 1, pid=pid, twin=twin, cross=cross)
        return polys


def polygons_or_points(g):
    if g.is_empty:
        return []
    if hasattr(g, "geoms"):
        return [p for sub in g.geoms for p in polygons_or_points(sub)]
    if isinstance(g, Point):
        return [g]
    if isinstance(g, LineString):
        return [Point(c) for c in g.coords]
    return []


def mirror_attached(polys, root, text_geom):
    """左側の棘(枝・小さな棘を含む)を鏡映しにして右側に置く。
    文字は左右非対称なので、鏡映しの根元が右側の文字に乗っているとは限らない。
    そこで根元だけを右側の文字のいちばん近い点まで引き寄せ、根元から離れるほど
    引き寄せを弱める。先端側は完全な鏡映しになるので、シルエットは左右対称に保たれる。"""
    m = np.array([-root[0], root[1]])
    snapped = Point(m) if text_geom.contains(Point(m)) else nearest_points(text_geom, Point(m))[0]
    off = np.array(snapped.coords[0]) - m
    reach = max(25.0, 3 * float(np.linalg.norm(off)))  # 引き寄せが効く範囲

    def bend(c):
        d = np.linalg.norm(c - m, axis=1)
        k = np.clip(1 - d / reach, 0, 1) ** 2
        return c + k[:, None] * off

    out = []
    for g in polys:
        g = affinity.scale(g, -1, 1, origin=(0, 0))
        if np.linalg.norm(off) > 0.01:
            g = clean(shapely.transform(shapely.segmentize(g, 3.0), bend))
        out.append(g)
    return out


def aim(seed, P, height):
    """骨格の向きを、外形の中心から外へ向かう向きに少し寄せる"""
    d = np.array([math.cos(seed.ang), math.sin(seed.ang)])
    r = np.array([seed.pos[0] / (W / 2), seed.pos[1] / (height / 2)])
    r /= np.linalg.norm(r) + 1e-9
    v = d + P.radial * r
    return math.atan2(v[1], v[0]), float(d @ r)


# ============================================================
# 5. 液だれ(枝の処理が終わったロゴに、後から垂らす)
# ============================================================
class DripParams:
    """液だれの量(0..1)ひとつから、液だれのパラメータを決める。0 なら液だれ無し"""

    def __init__(self, amount=0.0):
        a = self.amount = float(np.clip(amount, 0, 1))
        lerp = lambda lo, hi: lo + (hi - lo) * a
        self.spacing = lerp(30, 7)                     # 下向きの縁を調べる縦線の間隔
        self.prob = lerp(0.35, 0.8)                    # 調べた縁のうち実際に垂らす割合
        self.length = (lerp(5, 14), lerp(14, 46))      # 長さの範囲
        self.min_thick = 5.0                           # この太さ未満の所(枝先など)からは垂らさない
        self.width = (0.3, 0.55)                       # 垂れの根元の太さ(その場所の太さに対する比)
        self.max_width = 9.0                           # 垂れの根元の太さの上限
        self.facing = 0.5                              # 縁の向きの下向き成分がこれ以上なら垂らせる(1 = 真下)
        self.clearance = 4.0                           # 下にある別の部分との最小のすき間


def drip_polygon(x, y, length, width, rng, sgn):
    """1本の液だれ: 付け根は縁となめらかにつながり、下へ行くほど細く、先端は尖る"""
    n = max(4, int(length / 2.5))
    ys = y - np.linspace(0, length, n)
    sway = rng.normal(0, 0.6) * np.sin(np.linspace(0, np.pi, n)) * sgn  # わずかな揺れ(左右で鏡映し)
    spine = np.column_stack([x + sway, ys])
    s = np.linspace(0, length, n)
    w = width * (1 - s / length) ** 0.9 * (1 + 0.8 * np.exp(-s / (0.8 * width)))
    return stroke_polygon(spine, w)


def add_drips(logo, amount, env, seed=0, symmetric=True):
    """ロゴ(文字 + 枝)の下向きの縁から液だれを垂らす。
    縦の調べ線を x = 0 について左右対称な位置に置き、乱数を「何本目の線か」と
    「その線で上から何番目の縁か」から作る。左右対称な部分からは左右同じ液だれが垂れる。"""
    D = DripParams(amount)
    if D.amount <= 0:
        return logo
    minx, miny, maxx, maxy = env.bounds
    E = rasterize(env, scale=1.0, pad=4)          # 外形の範囲の格子(1 単位 = 1 マス)
    env_mask = E.mask
    mask = rasterize_like(logo, E)                # ロゴを同じ格子に描く
    dist = ndimage.distance_transform_edt(mask)
    gy, gx = np.gradient(ndimage.gaussian_filter(mask.astype(float), 1.5))
    H, Wd = mask.shape

    ks = np.arange(int(max(abs(minx), abs(maxx)) / D.spacing) + 1)
    columns = [(k, sgn) for k in ks for sgn in ((-1, 1) if symmetric else (1,))]
    drips = []
    for k, sgn in columns:
        jit = np.random.default_rng([seed, 7, int(k)]).uniform(-0.3, 0.3) * D.spacing
        x = sgn * ((k + 0.5) * D.spacing + jit)
        c = int(round(x - E.x0))
        if not 0 <= c < Wd:
            continue
        col = mask[:, c]
        edges = np.nonzero(col[:-1] & ~col[1:])[0]  # 上が白・下が黒 = 下向きの縁
        for order, r in enumerate(edges):
            g = np.hypot(gx[r, c], gy[r, c])
            if g < 1e-6 or -gy[r, c] / g < D.facing:
                continue  # 横や上を向いた縁からは垂らさない
            thick = 2 * dist[max(r - 2, 0), c]
            if thick < D.min_thick:
                continue  # 枝先などの細い所からは垂らさない
            h = np.random.default_rng([seed, 11, int(k), order])
            if h.random() > D.prob:
                continue
            below = col[r + 1:] | ~env_mask[r + 1:, c]  # 下にある別の部分、または外形の外
            hit = np.nonzero(below)[0]
            free = float(hit[0]) if len(hit) else float(len(below))
            L = min(h.uniform(*D.length), free - D.clearance)
            if L < 4:
                continue
            w = min(thick * h.uniform(*D.width), D.max_width)
            y = E.y1 - r - 0.5
            drips.append(drip_polygon(x, y + 1.5, L + 1.5, w, h, sgn))
    if not drips:
        return logo
    return clean(unary_union([logo] + drips))


# ============================================================
# 5〜6. 組み立て
# ============================================================
def make_logo(text, font_path, brutality=0.5, shape="wing", seed=0, symmetric=True, debug=False,
              text_width=0.78, fill=0.55, height=None, collide=True, flow=True, thin_bars=True,
              gnarly=True, drip=0.0):
    """text_width / fill: 文字が占める幅と高さ(外形に対する比)。行数が多いときは
    text_width を小さく、外形を縦長(height を大きく)にすると文字が潰れない。
    collide: 棘同士の衝突回避を使うか
    flow: 棘の巻く向きを揃えるか / thin_bars: 横画を細めるか
    gnarly: 枝を「根元が太く、節くれだち、先端だけ尖る」形にするか
    drip: 液だれの量(0..1)。ブルータル度とは独立。0 なら液だれ無し"""
    P = Params(brutality)
    P.flow, P.thin_bars, P.gnarly = flow, thin_bars, gnarly
    height = height or SHAPE_HEIGHT[shape]
    env = envelope_polygon(shape, height)

    base = text_to_geometry(text, font_path, P.tracking, P.line_gap)
    text_geom = warp_into_envelope(base, shape, height, text_width=text_width, fill=fill, warp=P.warp)

    if P.thin_bars:
        text_geom = thin_horizontals(text_geom, P.thin_h)
    text_geom = roughen(text_geom, P.rough, 14.0, seed)

    # 出発点は3種類: ストロークの端 / 上下の縁 / 外形の輪郭へ向かうもの
    stroke, skel, R, dist = stroke_end_seeds(text_geom)
    # ストロークの端は、位置から作った乱数で spike_ratio の割合だけ残す(端の数や順番に左右されない)
    for s in stroke:
        s.key = (40, *_qpos(s.pos))
    stroke = [s for s in stroke if _key_rng(seed, *s.key).random() < P.spike_ratio]
    faces = face_seeds(text_geom, P.face_spacing, seed, R, dist)
    for s in faces:
        s.key = (41, *_qpos(s.pos))
    wings = wing_seeds(text_geom, env, P.n_wing, seed, R, dist)

    occ = Occupancy(env, text_geom, symmetric) if collide else None
    grower = Grower(env, P, occ)
    spikes = []
    pid = [0]

    def emit(s, ang, L, target=None, inward=False, thicken=None):
        """左側の棘を伸ばし、対称モードなら右側に鏡映しの棘も伸ばす"""
        pid[0] += 1
        h = _key_rng(seed, 50, *s.key)  # この出発点だけの乱数(ほかの出発点の増減に左右されない)
        sub = int(h.integers(1 << 31))
        cross = bool(h.random() < P.cross)
        w = s.width
        if P.gnarly and (cross or inward):
            w *= P.cross_width  # 文字を横切る棘・内向きの棘は細くして、文字が塊に埋もれないようにする
        out = grower.grow(s.pos, ang, w, L, np.random.default_rng(sub), 1, target=target, pid=pid[0], cross=cross,
                          thicken=thicken)
        if symmetric:
            out += mirror_attached(out, s.pos, text_geom)
        return out

    # 外形の輪郭を描く棘を先に伸ばす(後から伸ばす短い棘が、その間を縫うように避ける)
    for s in wings:
        L = float(np.linalg.norm(s.target - s.pos)) * P.wing_reach
        spikes += emit(s, s.ang, L, target=s.target, thicken=P.thicken_wing)  # 長い脚になるので根元を太くしてよい
    for is_face, s in [(False, s) for s in stroke] + [(True, s) for s in faces]:
        if symmetric and s.pos[0] > 0:
            continue  # 対称モードでは左半分の出発点だけ使い、右は鏡映しで作る
        ang, outward = aim(s, P, height)
        if is_face and outward < 0:
            continue  # 縁から内向きに出る棘は文字をつぶすだけなので出さない
        if is_face and P.gnarly:
            # 縁から出る棘は間隔が狭いので、根元が太いと隣どうしがくっついて塊になる。間隔に合わせて細くする
            s = Seed(s.pos, s.ang, min(s.width, P.face_root * P.face_spacing), s.key)
        L = grower.room(s.pos, ang) * P.reach * _key_rng(seed, 51, *s.key).uniform(0.55, 1.0) \
            * (1.0 if outward > -0.2 else P.inward)
        spikes += emit(s, ang, L, inward=outward <= -0.2)
    seeds = stroke + faces + wings

    logo = unary_union([text_geom] + spikes)
    logo = logo.buffer(P.close_r).buffer(-P.close_r)  # クロージング: 狭い隙間を埋めて溶け合わせる
    logo = simplify(logo.intersection(env), 0.3)

    # 枝の処理が終わってから、液だれを垂らす(文字の下だけでなく、枝の下側からも垂れる)
    if drip > 0:
        logo = add_drips(logo, drip, env, seed=seed, symmetric=symmetric)
        logo = simplify(logo.intersection(env), 0.3)

    if debug:
        return logo, dict(base=base, text=text_geom, env=env, seeds=seeds, skel=skel, raster=R)
    return logo


# ============================================================
# 6. 組み立て(新しい方式): 太い棘と小さい棘でルールを分ける
# ============================================================
# 2026-12-16 に比較用に入れた方式。generate_svg() はこちらを使う(make_logo は以前の方式)。
#   - 文字は 1 文字ずつ形を持っておく(歪め方は以前と同じ)。文字ごとの穴と開口部には太い棘を入れない
#   - 太い棘: 本数は少なく、左右対称。セリフが付きうる場所と向き(画の端で、画の向きにほぼ直角)から
#     生え始め、そのあと外形の輪郭上の点へ向かう。根元は画の芯に置き、太さは画の太さをもとにする。
#     右側は、左の棘の中心線を鏡映しにし、根元側だけ右の文字の芯へつなぎ直してから形にする
#   - 小さい棘: 画の端、上下の縁、左右の縁から出す。根元が太く、短い。左右で別々に生やし、文字をまたいでよい
#   - 糸: 輪郭の 2 点をつなぐ、たるんだ細い弧。量(web)は液だれと同じく、ブルータル度とは別に指定する
#   - 全体のクロージングはせず、太い棘の付け根だけ丸くつなぐ
def text_to_glyphs(text, font_path, tracking=0.0, line_gap=0.0):
    """text_to_geometry と同じ並べ方で、文字ごとのポリゴンのリストを返す(空白など形のない文字は含まない)"""
    font = TTFont(font_path)
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    hmtx = font["hmtx"]
    lines = []
    for line in text.split("\n"):
        x, parts = 0.0, []
        for ch in line:
            gname = cmap.get(ord(ch))
            if gname is None:
                continue
            pen = FlattenPen(gs)
            gs[gname].draw(pen)
            g = contours_to_geometry(pen.contours)
            if not g.is_empty:
                parts.append(affinity.translate(g, x, 0))
            x += hmtx[gname][0] + tracking * upm
        if parts:
            lines.append(parts)
    bounds = [unary_union(parts).bounds for parts in lines]
    target_w = max(b[2] - b[0] for b in bounds)
    out, y = [], 0.0
    for parts, (minx, miny, maxx, maxy) in zip(lines, bounds):
        s = min(target_w / (maxx - minx), 1.6)  # 短い行が巨大になりすぎないように
        w2, h2 = (maxx - minx) * s, (maxy - miny) * s
        dx, dy = -(minx + w2 / 2), y - maxy
        out += [affinity.translate(affinity.scale(g, s, s, origin=(minx, maxy)), dx, dy) for g in parts]
        y = y - h2 - h2 * line_gap
    return out


def warp_parts(parts, kind, height, text_width=0.78, fill=0.55, warp=0.7):
    """warp_into_envelope と同じ変形を、文字ごとのポリゴンにかける(変形の範囲は全体でそろえる)"""
    b = np.array([p.bounds for p in parts])
    minx, miny, maxx, maxy = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
    half_w = text_width * W / 2
    nat_half_h = (maxy - miny) / (maxx - minx) * half_w

    def f(c):
        u = (c[:, 0] - minx) / (maxx - minx) * 2 - 1
        v = (c[:, 1] - miny) / (maxy - miny)
        X = u * half_w
        top, bot = envelope_profile(kind, X / (W / 2), ornament=False)
        t = (1 - warp) * nat_half_h + warp * fill * top * height / 2
        bb = (1 - warp) * -nat_half_h + warp * fill * bot * height / 2
        t = np.minimum(t, 0.85 * top * height / 2)
        bb = np.maximum(bb, 0.85 * bot * height / 2)
        return np.column_stack([X, bb + v * (t - bb)])

    return [clean(shapely.transform(shapely.segmentize(p, 3.0), f)) for p in parts]


def side_seeds(geom, spacing, seed, R, dist):
    """左向き・右向きの縁から横に伸ばす小さい棘の出発点。face_seeds の横版(横の調べ線と外周の交点)。
    櫛の歯のように並ばないよう、65% に間引き、縁に沿った位置と角度をばらつかせる。"""
    minx, miny, maxx, maxy = geom.bounds
    pg = prep(geom)
    rings = [p.exterior for p in polygons_of(geom)]
    ring_arr = np.array(rings, dtype=object)
    outline = MultiLineString([LineString(r.coords) for r in rings])
    seeds = []
    for k in range(int(max(abs(miny), abs(maxy)) / spacing) + 1):
        jit = _key_rng(seed, 22, k).uniform(-0.3, 0.3) * spacing
        for sgn in (-1, 1):
            y = sgn * ((k + 0.5) * spacing + jit)
            hit = LineString([(minx - 1, y), (maxx + 1, y)]).intersection(outline)
            xs = sorted({round(float(q.coords[0][0]), 9) for q in polygons_or_points(hit)})
            for order, x in enumerate(xs):
                a = np.array([x, y])
                pt = Point(a)
                ring = rings[int(np.argmin(shapely.distance(ring_arr, pt)))]  # この交点が載っている輪郭
                t0 = ring.project(pt)
                p0 = np.array(ring.interpolate(t0 - 0.5).coords[0])
                p1 = np.array(ring.interpolate(t0 + 0.5).coords[0])
                t = (p1 - p0) / (np.linalg.norm(p1 - p0) + 1e-9)
                n = np.array([t[1], -t[0]])
                if pg.contains(Point(a + n * 1.5)):
                    n = -n
                if abs(n[0]) < 0.75:
                    continue  # 左右を向いた縁だけ
                if pg.intersects(LineString([a + n * 2, a + n * 14])):
                    continue  # すぐ隣の文字に当たる向きは出さない
                q = a - n * 4
                r, c = int(round((R.y1 - q[1]) * R.scale)), int(round((q[0] - R.x0) * R.scale))
                if not (0 <= r < dist.shape[0] and 0 <= c < dist.shape[1]):
                    continue
                h = _key_rng(seed, 23, sgn * (k + 1), order)
                if h.random() > 0.65:
                    continue  # 間引く
                a = np.array(ring.interpolate(t0 + h.uniform(-0.45, 0.45) * spacing).coords[0])  # 縁に沿ってずらす
                w = float(np.clip(2 * dist[r, c] / R.scale, 4, 24)) * h.uniform(0.35, 0.75)
                seeds.append(Seed(a - n * w * 0.6, math.atan2(n[1], n[0]) + h.normal(0, 0.28), w))
    return seeds


def make_logo2(text, font_path, brutality=0.5, shape="wing", seed=0, text_width=0.78, fill=0.55, height=None,
               drip=0.0, thick=True, web=0.0):
    """新しい方式の組み立て。thick: 太い棘を生やすか / web: 糸の量(0..1。0 なら糸なし)"""
    P = Params(brutality)
    b = P.brutality
    height = height or SHAPE_HEIGHT[shape]
    env = envelope_polygon(shape, height)
    half_w = text_width * W / 2
    mirror = lambda g: affinity.scale(g, -1, 1, origin=(0, 0))

    glyphs = warp_parts(text_to_glyphs(text, font_path, P.tracking, P.line_gap), shape, height,
                        text_width=text_width, fill=fill, warp=P.warp)
    text_geom = roughen(clean(unary_union(glyphs)), P.rough * 0.6, 14.0, seed)
    # 文字ごとの穴と開口部(文字の凸包から文字を引いた部分)。太い棘を入れない
    zone = unary_union([g.convex_hull.difference(g.buffer(1.0)).buffer(-1.5) for g in glyphs]).difference(text_geom)

    ends, skel, R, dist = stroke_end_seeds(text_geom)
    sk = np.argwhere(skel)
    sk_pts = np.array([R.to_world(r, c) for r, c in sk])    # 画の芯(骨格)の点
    sk_w = 2 * dist[sk[:, 0], sk[:, 1]] / R.scale            # その場所の画の太さ
    med = float(np.median(sk_w))
    room = Grower(env, P, None).room

    # ---------- 太い棘 ----------
    # 候補: 画の端ごとに、画の向きにほぼ直角(25 度だけ先へ傾ける)の左右 2 方向 = セリフが付きうる向き
    phi = math.radians(25.0)
    cands = []
    for s in ends:
        if s.pos[0] > 0:
            continue  # 左半分だけ使い、右は鏡映しで作る
        d = np.array([math.cos(s.ang), math.sin(s.ang)])
        root = s.pos + d * 2.0
        near_w = sk_w[np.linalg.norm(sk_pts - root, axis=1) < 1.2 * med]  # 端の近くの画の太さ(端そのものは細いことがある)
        w = float(np.clip(0.85 * (near_w.max() if len(near_w) else med), 6, med))
        rhat = root / (np.linalg.norm(root) + 1e-9)
        for side in (1, -1):
            v = np.array([-d[1], d[0]]) * side * math.cos(phi) + d * math.sin(phi)
            v /= np.linalg.norm(v)
            a0 = root + v * (0.6 * s.width + 3)
            probe = LineString([a0, a0 + v * 45])
            if probe.intersection(text_geom).length > 6 or probe.intersection(zone).length > 10:
                continue  # すぐ文字や開口部に当たる向きは使わない
            score = float(v @ rhat) + 0.4 * abs(root[0]) / half_w \
                + 0.15 * _key_rng(seed, 60, *_qpos(root), side + 1).random()  # 外向きで、外側の文字にあるものを優先
            cands.append((score, root, v, w, rhat))
    cands.sort(key=lambda c: -c[0])

    P.flare = 0.0              # 根元を膨らませない
    P.knot_bulge = False       # 節で太らせない(折れ曲がりは残る)
    P.w_cap = min(P.w_cap, med)
    occ = Occupancy(env, text_geom, True)
    occ.block(unary_union([zone, mirror(zone)]).difference(occ.text))
    grower = Grower(env, P, occ)
    thick_polys, roots, chosen = [], [], []
    n_thick = int(round(3 + 3 * b)) if thick else 0
    for score, root, v, w, rhat in cands:
        if len(chosen) >= n_thick:
            break
        if any(np.linalg.norm(root - r) < 1.2 * med and v @ u > 0.5 for r, u in chosen):
            continue  # 同じ場所から同じ向きには出さない
        vb = v + 0.6 * rhat  # 生え始めはセリフの向き、そのあとはこの向きにある外形の輪郭上の点へ
        vb /= np.linalg.norm(vb)
        far = room(root, math.atan2(vb[1], vb[0]))
        grower.trace, grower.trace_extra = [], []
        out = grower.grow(root, math.atan2(v[1], v[0]), w, far * P.wing_reach * 0.95,
                          np.random.default_rng(int(_key_rng(seed, 61, *_qpos(root)).integers(1 << 31))), 1,
                          target=root + vb * far, pid=len(chosen) + 1, thicken=1.0)
        trace, extra = grower.trace, grower.trace_extra
        if not out or not trace or np.linalg.norm(trace[0][0][-1] - trace[0][0][0]) < 45:
            continue
        chosen.append((root, v))
        thick_polys += out
        roots.append((root, w))
        # 右側: 中心線を鏡映しにし、根元側だけ右の文字の芯へつなぎ直す(先端側は完全な鏡映し)
        m_root = trace[0][0][0] * np.array([-1.0, 1.0])
        jr = int(np.argmin(((sk_pts - m_root) ** 2).sum(1)))
        off = sk_pts[jr] - m_root
        reach = max(40.0, 3 * float(np.linalg.norm(off)))
        ws = min(1.0, float(sk_w[jr]) / max(trace[0][1][0], 1e-6))
        for spine, widths in trace:
            sm = spine * np.array([-1.0, 1.0])
            k = np.clip(1 - np.linalg.norm(sm - m_root, axis=1) / reach, 0, 1) ** 2
            thick_polys.append(stroke_polygon(sm + k[:, None] * off, widths * (1 - (1 - ws) * k)))
        thick_polys += [mirror(g) for g in extra]
        roots.append((sk_pts[jr], w))
    grower.trace = grower.trace_extra = None
    J1 = unary_union([text_geom] + thick_polys)

    # ---------- 小さい棘 ----------
    th = float(np.clip(0.36 * med, 5.0, 11.0))  # 根元の太さの基準
    R1 = rasterize(J1)
    dist1 = ndimage.distance_transform_edt(R1.mask)
    P.knots, P.thorns, P.w_min, P.tip_slope, P.step = 0.0, 0.0, 1.2, 0.4, 3.0
    g2 = Grower(env, P, Occupancy(env, J1, False))
    thin, pid = [], 0
    seeds = [("end", s) for s in ends if _key_rng(seed, 40, *_qpos(s.pos)).random() < P.spike_ratio]
    seeds += [("face", s) for s in face_seeds(J1, P.face_spacing * 0.75, seed, R1, dist1)]
    seeds += [("side", s) for s in side_seeds(J1, P.face_spacing * 0.5, seed, R1, dist1)]
    for kind, s in seeds:
        key = ({"end": 40, "face": 41, "side": 42}[kind], *_qpos(s.pos))
        ang, outward = aim(s, P, height)
        if kind != "end" and outward < 0:
            continue
        hv = _key_rng(seed, 51, *key)
        w = min(th * hv.uniform(0.65, 1.2), max(s.width, 4.0) * 1.5)                                # 根元の太さもばらつかせる
        L = w * hv.uniform(2.2 + 0.6 * b, 3.8 + 1.6 * b) * (1.0 if outward > -0.2 else P.inward)  # 長さは根元の太さの 2〜5 倍ほど
        pid += 1
        thin += g2.grow(s.pos, ang, w, L, np.random.default_rng(int(_key_rng(seed, 50, *key).integers(1 << 31))),
                        1 if s.pos[0] <= 0 else -1, pid=pid, twin=False, cross=True, thicken=1.0)

    # ---------- 糸 ----------
    n_web = int(round(45 * float(np.clip(web, 0, 1))))
    if n_web:
        rng = np.random.default_rng([int(seed), 77])
        B = np.vstack([np.array(p.exterior.interpolate(t).coords[0])
                       for p in polygons_of(J1) for t in np.arange(0, p.exterior.length, 12.0)])
        made, tries = 0, 0
        while made < n_web and tries < n_web * 40:
            tries += 1
            a = B[rng.integers(len(B))]
            dd = np.linalg.norm(B - a, axis=1)
            c = np.nonzero((dd > 45) & (dd < 170))[0]
            if not len(c):
                continue
            q = B[c[rng.integers(len(c))]]
            seg = LineString([a, q])
            if seg.intersection(J1).length > 0.3 * seg.length:
                continue  # 文字や太い棘の中ばかりを通る線は張らない
            mid = (a + q) / 2
            nrm = np.array([-(q - a)[1], (q - a)[0]]) / np.linalg.norm(q - a)
            if nrm @ (-mid) < 0:
                nrm = -nrm  # 中心のほうへたるませる
            ctrl = mid + nrm * rng.uniform(0.12, 0.28) * np.linalg.norm(q - a)
            t = np.linspace(0, 1, 22)[:, None]
            pts = (1 - t) ** 2 * a + 2 * t * (1 - t) * ctrl + t ** 2 * q
            thin.append(stroke_polygon(pts, 1.5 + 1.8 * (2 * t[:, 0] - 1) ** 2))
            made += 1

    # ---------- 仕上げ: 太い棘の付け根だけ丸くつなぐ ----------
    keep = []
    if roots:
        near = unary_union([Point(r).buffer(1.6 * w + 6) for r, w in roots])
        zs = zone.buffer(-1.0)
        for piece in polygons_of(J1.buffer(5).buffer(-5).difference(J1)):
            if 0.3 < piece.area < 90 and piece.intersects(near) and piece.intersection(zs).area < 0.25 * piece.area:
                keep.append(piece)
    logo = simplify(unary_union([J1] + keep + thin).intersection(env), 0.3)
    if drip > 0:
        logo = add_drips(logo, drip, env, seed=seed, symmetric=True)
        logo = simplify(logo.intersection(env), 0.3)
    return logo


# ============================================================
# 7. 書き出し(SVG の文字列)と入口
# ============================================================
def svg_string(geom, fg="#ececec", bg="#0c0c0c", pad=20):
    """試作の to_svg と同じ SVG を、ファイルに書かずに文字列で返す"""
    if geom.is_empty:
        raise ValueError("ロゴが空です")
    minx, miny, maxx, maxy = geom.bounds
    w, h = maxx - minx + 2 * pad, maxy - miny + 2 * pad
    ring = lambda cs: "M" + " L".join(f"{x - minx + pad:.1f},{maxy - y + pad:.1f}" for x, y in cs) + "Z"
    d = " ".join(ring(r.coords) for p in polygons_of(geom) for r in [p.exterior, *p.interiors])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}">'
            f'<rect width="100%" height="100%" fill="{bg}"/>'
            f'<path d="{d}" fill="{fg}" fill-rule="evenodd"/></svg>')


def missing_characters(text, font_path):
    """フォントにない文字(改行と空白を除く)を、出てきた順に重複なしで返す"""
    cmap = TTFont(font_path, lazy=True).getBestCmap() or {}
    out = []
    for ch in text:
        if ch in "\n\r" or ch.isspace() or ord(ch) in cmap or ch in out:
            continue
        out.append(ch)
    return out


def generate_svg(text, font_path, brutality=0.5, shape="wing", seed=0, drip=0.0,
                 text_width=0.78, fill=0.55, height=None, symmetric=True, thick=True, web=0.0):
    """make_logo() + to_svg() 相当。SVG の文字列を返す。
    フォントにない文字は飛ばす(どの文字もなければ ValueError)。"""
    missing = set(missing_characters(text, font_path))
    if not any(not ch.isspace() and ch not in missing for ch in text):
        raise ValueError("フォントにある文字がありません")
    # 新しい方式(make_logo2)で作る。thick: 太い棘を生やすか / web: 糸の量(0..1)。
    # 新しい方式はいつも左右対称なので、symmetric は使わない(以前の呼び方と合わせるために残している)
    logo = make_logo2(text, font_path, brutality=brutality, shape=shape, seed=int(seed),
                      text_width=text_width, fill=fill, height=height, drip=drip, thick=bool(thick), web=float(web))
    return svg_string(logo)
