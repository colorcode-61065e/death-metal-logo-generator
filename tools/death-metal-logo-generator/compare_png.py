"""置き換えの前後で見本のロゴを PNG で並べる。

左が試作(scikit-image を使う元の版)、右が配信用モジュール(scikit-image を使わない版)。
3 つの文字列 × ブルータル度 0.5 / 1.0(液だれ 0)と、液だれ 0.6 の 1 例を並べる。

使い方(リポジトリのルートで):
  python tools/death-metal-logo-generator/compare_png.py
出力: tools/death-metal-logo-generator/out/compare.png
"""
from __future__ import annotations

import samples

new = samples.import_module()
ref = samples.import_reference()

OUT_DIR = samples.TOOLS_DIR / "out"
FG = (236, 236, 236)


def render(mod, text, font, b, drip, title):
    lay = samples.layout_for(text)
    logo = mod.make_logo(text, str(samples.FONTS[font]), brutality=b, shape=samples.SHAPE, seed=samples.SEED,
                         drip=drip, **lay)
    env = ref.envelope_polygon(samples.SHAPE, lay["height"])
    c = ref.Canvas(env.bounds, width=640)
    c.outline(env, (45, 45, 45))
    c.fill(logo, FG)
    c.label(title)
    return c.image()


def main():
    conditions = [(t, f, b, 0.0) for t, f in samples.TEXTS for b in samples.BRUTALITIES]
    conditions.append((samples.TEXTS[2][0], samples.TEXTS[2][1], 1.0, 0.6))
    images = []
    for text, font, b, drip in conditions:
        name = f"{samples.label(text)} / {font} / b {b} / drip {drip}"
        images.append(render(ref, text, font, b, drip, f"before (skimage)  {name}"))
        images.append(render(new, text, font, b, drip, f"after (numpy)  {name}"))
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / "compare.png"
    ref.stack(images, cols=2).save(path)
    print(path)


if __name__ == "__main__":
    main()
