"""
brutal_logo_poc.py
デスメタル(ブルータル)ロゴを「フォントのアウトライン + 幾何処理」だけで作る試作。
画像生成モデルは使わない。

処理の流れ
  1. 文字列 → フォントのアウトライン → shapely のポリゴン
  2. 外形(エンベロープ)を作り、文字をその中に歪めて収める
  3. 文字を画像にして骨格(スケルトン)を取り、棘の出発点と向きを決める
  4. 出発点から棘を伸ばす(ゆらぎ + 先端の巻き + 枝分かれ)。外形からはみ出しそうなら曲げる
  5. 左右対称にする(左の棘を鏡映しにして、右側の文字に根元を付け直す)
  6. 全部を合体(union)し、狭い隙間を埋める(クロージング)
  7. SVG / PNG に書き出す

依存: numpy scipy scikit-image shapely>=2 fonttools pillow
使い方: python brutal_logo_poc.py path/to/font.ttf
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass

import numpy as np
import shapely
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import nearest_points, unary_union
from shapely.prepared import prep
from skimage.measure import find_contours
from skimage.morphology import skeletonize

W = 1000.0  # 外形の幅。座標は x が -W/2..W/2、y は上が正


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


def _ring_samples(geom, spacing, rng):
    """輪郭上の点と外向き法線を、ほぼ等間隔に取り出す"""
    for p in polygons_of(geom):
        ring = p.exterior
        for s in np.arange(rng.uniform(0, spacing), ring.length, spacing):
            a = np.array(ring.interpolate(s).coords[0])
            b = np.array(ring.interpolate(s + 1.0).coords[0])
            t = (b - a) / (np.linalg.norm(b - a) + 1e-9)
            n = np.array([t[1], -t[0]])
            if p.contains(Point(a + n * 1.5)):
                n = -n
            yield a, n


def face_seeds(geom, spacing, rng, R, dist):
    """上向き・下向きの縁から縦に伸ばす棘(縦画を上下に延長する、ブルータルロゴの定番)"""
    seeds = []
    for a, n in _ring_samples(geom, spacing, rng):
        if abs(n[1]) < 0.75:
            continue
        q = a - n * 4  # 少し内側でストロークの太さを測る
        r, c = int(round((R.y1 - q[1]) * R.scale)), int(round((q[0] - R.x0) * R.scale))
        if not (0 <= r < dist.shape[0] and 0 <= c < dist.shape[1]):
            continue
        w = float(np.clip(2 * dist[r, c] / R.scale, 4, 24)) * rng.uniform(0.35, 0.75)
        seeds.append(Seed(a - n * w * 0.6, math.atan2(n[1], n[0]) + rng.normal(0, 0.12), w))
    return seeds


def wing_seeds(geom, env, n, rng, R, dist, min_gap=50):
    """外形の境界の左半分に目標点を置き、そこに一番近い文字の点から目標へ向かう棘を出す。
    外形の輪郭(シルエット)を棘の先端で描くための仕掛け。"""
    cand = []
    for s in np.linspace(0, env.exterior.length, 240, endpoint=False):
        q = env.exterior.interpolate(s)
        if q.x < -20 and geom.distance(q) > min_gap:
            cand.append(np.array(q.coords[0]))
    if not cand:
        return []
    pick = rng.choice(len(cand), size=min(n, len(cand)), replace=False)
    seeds = []
    for i in pick:
        tgt = cand[i]
        root = np.array(nearest_points(geom, Point(tgt))[0].coords[0])
        d = (tgt - root) / np.linalg.norm(tgt - root)
        q = root - d * 5
        r, c = int(round((R.y1 - q[1]) * R.scale)), int(round((q[0] - R.x0) * R.scale))
        w = 2 * dist[r, c] / R.scale if 0 <= r < dist.shape[0] and 0 <= c < dist.shape[1] else 8
        w = float(np.clip(w, 6, 26))
        s = Seed(root - d * w * 0.6, math.atan2(d[1], d[0]), w)
        s.target = tgt
        seeds.append(s)
    return seeds


def roughen(geom, amp, wavelength, rng):
    """輪郭をなめらかなノイズで法線方向にずらし、手で削ったような荒れを付ける"""
    if amp <= 0:
        return geom

    def ring(coords):
        c = np.asarray(coords)[:-1]
        d = np.roll(c, -1, 0) - np.roll(c, 1, 0)
        d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
        nrm = np.column_stack([d[:, 1], -d[:, 0]])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
        k = int(s[-1] / wavelength) + 2
        vals = rng.normal(0, 1, k)
        noise = np.interp(s / wavelength, np.arange(k), vals)
        c2 = c + nrm * (amp * noise)[:, None]
        return np.vstack([c2, c2[:1]])

    polys = [Polygon(ring(p.exterior.coords), [ring(h.coords) for h in p.interiors])
             for p in polygons_of(shapely.segmentize(geom, 2.0))]
    return clean(unary_union([clean(p) for p in polys]))


# ------------------------------------------------------------
# 字形の変形: 横画を細める(文字に穴は開けない)
# ------------------------------------------------------------
def mask_to_geometry(mask, R):
    """2値画像をポリゴンに戻す。輪郭を全部取り、偶奇規則(重なった回数が奇数の所を残す)で合成する"""
    m = np.pad(mask, 1)
    rings = []
    for c in find_contours(m.astype(float), 0.5):
        if len(c) < 4:
            continue
        xy = np.column_stack([R.x0 + (c[:, 1] - 1) / R.scale, R.y1 - (c[:, 0] - 1) / R.scale])
        p = Polygon(xy).buffer(0)
        if p.area > 2:
            rings.append(p)
    rings.sort(key=lambda p: -p.area)
    out = Polygon()
    for p in rings:
        out = out.symmetric_difference(p)
    return clean(out.simplify(0.4))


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


class Grower:
    def __init__(self, envelope, P, occ=None):
        self.inner = prep(envelope.buffer(-3))
        self.boundary = envelope.exterior
        self.half_h = (envelope.bounds[3] - envelope.bounds[1]) / 2
        self.P = P
        self.occ = occ

    def free(self, q, pid, left_text):
        """q に進んでよいか: 外形の内側で、ほかの棘に近すぎず、
        (一度文字の外に出た棘なら)文字にも戻らない"""
        if not self.inner.contains(Point(q)):
            return False
        if self.occ is None:
            return True
        v = self.occ.cell(q)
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
        for ku, amp, _ in knots:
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
        if P.gnarly:
            polys += self.thorn_polygons(spine, widths, thorns, sgn)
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
    rng = np.random.default_rng(seed)
    height = height or SHAPE_HEIGHT[shape]
    env = envelope_polygon(shape, height)

    base = text_to_geometry(text, font_path, P.tracking, P.line_gap)
    text_geom = warp_into_envelope(base, shape, height, text_width=text_width, fill=fill, warp=P.warp)

    if P.thin_bars:
        text_geom = thin_horizontals(text_geom, P.thin_h)
    text_geom = roughen(text_geom, P.rough, 14.0, rng)

    # 出発点は3種類: ストロークの端 / 上下の縁 / 外形の輪郭へ向かうもの
    stroke, skel, R, dist = stroke_end_seeds(text_geom)
    order = rng.permutation(len(stroke))
    stroke = [stroke[i] for i in order[: int(len(stroke) * P.spike_ratio)]]
    faces = face_seeds(text_geom, P.face_spacing, rng, R, dist)
    wings = wing_seeds(text_geom, env, P.n_wing, rng, R, dist)

    occ = Occupancy(env, text_geom, symmetric) if collide else None
    grower = Grower(env, P, occ)
    spikes = []
    pid = [0]

    def emit(s, ang, L, target=None, inward=False, thicken=None):
        """左側の棘を伸ばし、対称モードなら右側に鏡映しの棘も伸ばす"""
        pid[0] += 1
        sub = int(rng.integers(1 << 31))
        cross = bool(rng.random() < P.cross)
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
            s = Seed(s.pos, s.ang, min(s.width, P.face_root * P.face_spacing))
        L = grower.room(s.pos, ang) * P.reach * rng.uniform(0.55, 1.0) * (1.0 if outward > -0.2 else P.inward)
        spikes += emit(s, ang, L, inward=outward <= -0.2)
    seeds = stroke + faces + wings

    logo = unary_union([text_geom] + spikes)
    logo = logo.buffer(P.close_r).buffer(-P.close_r)  # クロージング: 狭い隙間を埋めて溶け合わせる
    logo = clean(logo.intersection(env).simplify(0.3))

    # 枝の処理が終わってから、液だれを垂らす(文字の下だけでなく、枝の下側からも垂れる)
    if drip > 0:
        logo = add_drips(logo, drip, env, seed=seed, symmetric=symmetric)
        logo = clean(logo.intersection(env).simplify(0.3))

    if debug:
        return logo, dict(base=base, text=text_geom, env=env, seeds=seeds, skel=skel, raster=R)
    return logo


# ============================================================
# 7. 書き出し
# ============================================================
def to_svg(geom, path, fg="#ececec", bg="#0c0c0c", pad=20):
    minx, miny, maxx, maxy = geom.bounds
    w, h = maxx - minx + 2 * pad, maxy - miny + 2 * pad
    ring = lambda cs: "M" + " L".join(f"{x - minx + pad:.1f},{maxy - y + pad:.1f}" for x, y in cs) + "Z"
    d = " ".join(ring(r.coords) for p in polygons_of(geom) for r in [p.exterior, *p.interiors])
    with open(path, "w") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}">'
                f'<rect width="100%" height="100%" fill="{bg}"/>'
                f'<path d="{d}" fill="{fg}" fill-rule="evenodd"/></svg>')


class Canvas:
    """PIL で描く簡易キャンバス(3倍で描いて縮小し、輪郭をなめらかにする)"""

    def __init__(self, bounds, width=900, pad=30, bg=(12, 12, 12), ss=3):
        minx, miny, maxx, maxy = bounds
        self.ss, self.pad = ss, pad
        self.k = (width - 2 * pad) / (maxx - minx)
        self.minx, self.maxy = minx, maxy
        self.size = (width, int((maxy - miny) * self.k + 2 * pad))
        self.img = Image.new("RGB", (self.size[0] * ss, self.size[1] * ss), bg)
        self.d = ImageDraw.Draw(self.img)

    def px(self, x, y):
        return ((self.pad + (x - self.minx) * self.k) * self.ss, (self.pad + (self.maxy - y) * self.k) * self.ss)

    def fill(self, geom, color, bg=(12, 12, 12)):
        for p in polygons_of(geom):
            self.d.polygon([self.px(*c) for c in p.exterior.coords], fill=color)
            for h in p.interiors:
                self.d.polygon([self.px(*c) for c in h.coords], fill=bg)

    def outline(self, geom, color, w=1.5):
        for p in polygons_of(geom):
            self.d.line([self.px(*c) for c in p.exterior.coords], fill=color, width=int(w * self.ss))

    def arrow(self, p, ang, length, color, w=1.5):
        q = (p[0] + length * math.cos(ang), p[1] + length * math.sin(ang))
        self.d.line([self.px(*p), self.px(*q)], fill=color, width=int(w * self.ss))
        r = 2.2 * self.ss
        x, y = self.px(*p)
        self.d.ellipse([x - r, y - r, x + r, y + r], fill=color)

    def label(self, text, color=(150, 150, 150)):
        font = ImageFont.load_default(size=15 * self.ss)
        self.d.text((10 * self.ss, 8 * self.ss), text, fill=color, font=font)

    def image(self):
        return self.img.resize(self.size, Image.LANCZOS)


def stack(images, cols=1, gap=6, bg=(40, 40, 40)):
    rows = math.ceil(len(images) / cols)
    cw = max(i.width for i in images)
    rh = [max(i.height for i in images[r * cols:(r + 1) * cols]) for r in range(rows)]
    out = Image.new("RGB", (cols * cw + (cols - 1) * gap, sum(rh) + (rows - 1) * gap), bg)
    y = 0
    for r in range(rows):
        for c, im in enumerate(images[r * cols:(r + 1) * cols]):
            out.paste(im, (c * (cw + gap), y))
        y += rh[r] + gap
    return out


if __name__ == "__main__":
    import os
    import time

    font = sys.argv[1] if len(sys.argv) > 1 else "PirataOne-Regular.ttf"
    text = "VOID\nCHRYSALIS"
    os.makedirs("out", exist_ok=True)
    FG = (236, 236, 236)

    # 途中経過の図
    t0 = time.time()
    logo, dbg = make_logo(text, font, brutality=0.6, shape="wing", seed=7, debug=True)
    print(f"1 logo: {time.time() - t0:.2f}s")
    bounds = dbg["env"].bounds
    c1 = Canvas(dbg["base"].bounds, pad=60)
    c1.fill(dbg["base"], FG)
    c1.label("1  font outline -> polygons")
    c2 = Canvas(bounds)
    c2.outline(dbg["env"], (90, 90, 90))
    c2.fill(dbg["text"], FG)
    c2.label("2  warp into envelope")
    c3 = Canvas(bounds)
    c3.outline(dbg["env"], (90, 90, 90))
    c3.fill(dbg["text"], (70, 70, 70))
    R = dbg["raster"]
    for r, cc in np.argwhere(dbg["skel"]):
        x, y = c3.px(*R.to_world(r, cc))
        c3.d.point((x, y), fill=(120, 170, 255))
    for s in dbg["seeds"]:
        c3.arrow(s.pos, s.ang, 22, (255, 90, 70))
    c3.label("3  skeleton + spike seeds")
    c4 = Canvas(bounds)
    c4.outline(dbg["env"], (60, 60, 60))
    c4.fill(logo, FG)
    c4.label("4  grow spikes, mirror, union")
    stack([c.image() for c in (c1, c2, c3, c4)], cols=1).save("out/pipeline.png")
    to_svg(logo, "out/logo.svg")

    # ブルータル度の比較
    ims = []
    for b in (0.15, 0.55, 0.95):
        lg = make_logo(text, font, brutality=b, shape="wing", seed=7)
        c = Canvas(envelope_polygon("wing", SHAPE_HEIGHT["wing"]).bounds)
        c.fill(lg, FG)
        c.label(f"brutality {b}")
        ims.append(c.image())
    stack(ims, cols=1).save("out/brutality.png")

    # 外形の比較
    ims = []
    for shp in ("wing", "trapezoid", "diamond", "circle"):
        lg = make_logo(text, font, brutality=0.7, shape=shp, seed=3)
        c = Canvas(envelope_polygon(shp, SHAPE_HEIGHT[shp]).bounds, width=600)
        c.outline(envelope_polygon(shp, SHAPE_HEIGHT[shp]), (55, 55, 55))
        c.fill(lg, FG)
        c.label(shp)
        ims.append(c.image())
    stack(ims, cols=2).save("out/shapes.png")
    print("done")
