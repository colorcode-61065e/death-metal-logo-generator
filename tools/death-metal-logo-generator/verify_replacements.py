"""scikit-image の置き換えが元の結果とおおむね一致することを確かめる。

  1. 骨格の端点: 同じ文字の形から、skimage の skeletonize と自前の細線化で端点を取り、
     2px 以内に対応する端点の割合を出す(目安 9 割以上)。
     あわせて、mask_to_geometry の置き換えも含めた新しい流れ全体で作った文字の形の端点とも比べる。
  2. mask_to_geometry: 同じ 2 値画像を、find_contours 版と長方形結合版でポリゴンに戻し、IoU を出す(目安 0.98 以上)。
  3. 参考: 完成したロゴ全体の IoU。配信用モジュールは乱数の作り方(荒らすノイズ・棘の出発点の選び方)を
     試作から変えたので、同じシードでも別の形になる(一致はしない)。
文字の形を荒らす処理(roughen)は、試作側・配信用側のどちらにも配信用モジュールの roughen を使う。
荒らし方の違いを混ぜずに、skeletonize と mask_to_geometry の置き換えだけを比べるため。

使い方(リポジトリのルートで):
  python tools/death-metal-logo-generator/verify_replacements.py
結果は tools/death-metal-logo-generator/out/verify_replacements.md にも書き出す。
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

import samples

new = samples.import_module()
ref = samples.import_reference()
from skimage.morphology import skeletonize as sk_skeletonize  # noqa: E402

OUT_DIR = samples.TOOLS_DIR / "out"


def endpoints(skel, R):
    nb = ndimage.convolve(skel.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant") - skel
    rc = np.argwhere(skel & (nb == 1))
    return np.array([R.to_world(r, c) for r, c in rc]).reshape(-1, 2)


def match_rate(a, b, tol=2.0):
    """a の端点のうち、b の端点が tol 以内にあるものの割合"""
    if len(a) == 0:
        return 1.0 if len(b) == 0 else 0.0
    if len(b) == 0:
        return 0.0
    d, _ = cKDTree(b).query(a)
    return float(np.mean(d <= tol))


def iou(a, b):
    union = a.union(b).area
    return 1.0 if union == 0 else a.intersection(b).area / union


def text_geometry(mod, text, font, b, seed):
    """make_logo() の前半(文字の形を作るまで)を、指定したモジュールで行う(荒らす処理だけは配信用モジュールのもの)"""
    P = mod.Params(b)
    lay = samples.layout_for(text)
    base = mod.text_to_geometry(text, str(samples.FONTS[font]), P.tracking, P.line_gap)
    g = mod.warp_into_envelope(base, samples.SHAPE, lay["height"], text_width=lay["text_width"],
                               fill=lay["fill"], warp=P.warp)
    if P.thin_bars:
        g = mod.thin_horizontals(g, P.thin_h)
    return new.roughen(g, P.rough, 14.0, seed), g, P


def thin_mask(geom, amount, min_tall=26):
    """thin_horizontals が mask_to_geometry に渡す 2 値画像を作る"""
    R = ref.rasterize(geom, scale=1.0, pad=4)
    m = R.mask
    if amount <= 0:
        return m, R
    vert = ndimage.binary_opening(m, structure=np.ones((min_tall, 1), bool))
    bars = ndimage.binary_erosion(m & ~vert, structure=np.ones((2 * amount + 1, 1), bool))
    return vert | bars, R


def main():
    rows = []
    for text, font in samples.TEXTS:
        for b in samples.BRUTALITIES:
            ref_geom, ref_unrough, P = text_geometry(ref, text, font, b, samples.SEED)
            new_geom, new_unrough, _ = text_geometry(new, text, font, b, samples.SEED)

            R = ref.rasterize(ref_geom)
            e_sk = endpoints(sk_skeletonize(R.mask), R)
            e_np = endpoints(new.skeletonize(R.mask), R)
            R2 = ref.rasterize(new_geom)
            e_flow = endpoints(new.skeletonize(R2.mask), R2)

            # mask_to_geometry: 横画を細めた 2 値画像(ブルータル度 0.5 では細めないので文字の形そのもの)
            m, Rm = thin_mask(ref_unrough, P.thin_h)
            g_old = ref.mask_to_geometry(m, Rm)
            g_new = new.mask_to_geometry(m, Rm)

            lay = samples.layout_for(text)
            kw = dict(brutality=b, shape=samples.SHAPE, seed=samples.SEED, **lay)
            logo_old = ref.make_logo(text, str(samples.FONTS[font]), **kw)
            logo_new = new.make_logo(text, str(samples.FONTS[font]), **kw)

            rows.append(dict(
                text=samples.label(text), font=font, b=b,
                n_sk=len(e_sk), n_np=len(e_np), n_flow=len(e_flow),
                same=min(match_rate(e_sk, e_np), match_rate(e_np, e_sk)),
                flow=min(match_rate(e_sk, e_flow), match_rate(e_flow, e_sk)),
                iou_mask=iou(g_old, g_new), iou_thin=iou(ref_unrough, new_unrough), iou_text=iou(ref_geom, new_geom), iou_logo=iou(logo_old, logo_new),
            ))

    lines = [
        "| 文字列 | フォント | ブルータル度 | 端点数 skimage / 自前 / 新しい流れ | 端点の一致(同じ形) | 端点の一致(新しい流れ) | IoU mask_to_geometry | IoU 文字の形(荒らす前) | IoU 文字の形(荒らした後) | IoU ロゴ全体(参考) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| `{r['text']}` | {r['font']} | {r['b']} | {r['n_sk']} / {r['n_np']} / {r['n_flow']} | "
                     f"{r['same']:.1%} | {r['flow']:.1%} | {r['iou_mask']:.4f} | {r['iou_thin']:.4f} | {r['iou_text']:.4f} | {r['iou_logo']:.4f} |")
    lines.append("")
    lines.append("端点の一致は、どちら向きに見ても 2px 以内に相手の端点がある割合(小さいほうを表示)。")
    lines.append("「同じ形」は同じ 2 値画像から骨格を取った比較、「新しい流れ」は mask_to_geometry の置き換えも含めて"
                 "作った文字の形から取った比較。")
    report = "\n".join(lines)
    print(report)
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "verify_replacements.md").write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
