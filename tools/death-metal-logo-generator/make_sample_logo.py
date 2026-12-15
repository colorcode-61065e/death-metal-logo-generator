"""読み込み中にプレビューに出す見本のロゴを作り直す。

画面の既定の設定(src/features/death-metal-logo-generator/defaultSettings.json)で generate_svg() を呼び、
src/features/death-metal-logo-generator/sample/ に次の 2 つを書く。
  sample-logo.svg   見本の SVG(生成した文字列そのまま)
  sample-logo.json  使った設定、文字の配置、SVG の SHA-256、Pyodide の版
既定の設定、Python のモジュール、フォント、Pyodide の版のどれかを変えたら作り直す。
作り直さないと、単体テスト(sampleLogo.test.ts)が設定の食い違いを知らせる。

サイトと同じ SVG にするため、サイトと同じ Pyodide で動かす(手元の Python では GEOS の版が違い、少し違う SVG になる)。
使い方(リポジトリのルートで):
  node tools/death-metal-logo-generator/pyodide/run.mjs tools/death-metal-logo-generator/make_sample_logo.py
"""
from __future__ import annotations

import hashlib
import json
import sys

import samples

OUT_DIR = samples.REPO_ROOT / "src" / "features" / "death-metal-logo-generator" / "sample"
SETTINGS = samples.REPO_ROOT / "src" / "features" / "death-metal-logo-generator" / "defaultSettings.json"


def generation_text(text: str) -> str:
    """画面の textForGeneration と同じ: 行の前後の空白と空の行を除く"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.strip() for line in lines if line.strip())


def main():
    if sys.platform != "emscripten":
        sys.exit("サイトと同じ Pyodide で動かしてください:\n"
                 "  node tools/death-metal-logo-generator/pyodide/run.mjs tools/death-metal-logo-generator/make_sample_logo.py")
    import pyodide  # noqa: E402  Pyodide の中でだけ読み込める

    module = samples.import_module()
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    text = generation_text(settings["text"])
    layout = samples.layout_for(text)
    font = samples.FONTS[samples.FONT_NAMES_BY_ID[settings["fontId"]]]
    svg = module.generate_svg(text, str(font), brutality=settings["brutality"], shape=settings["shape"],
                              seed=settings["seed"], drip=settings["drip"],
                              thick=settings["thick"], web=settings["web"], **layout)
    digest = hashlib.sha256(svg.encode("utf-8")).hexdigest()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "sample-logo.svg").write_bytes(svg.encode("utf-8"))
    info = {
        "settings": settings,
        "layout": {"textWidth": layout["text_width"], "fill": layout["fill"], "height": layout["height"]},
        "sha256": digest,
        "pyodide": pyodide.__version__,
        "madeBy": "tools/death-metal-logo-generator/make_sample_logo.py",
    }
    (OUT_DIR / "sample-logo.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{OUT_DIR / 'sample-logo.svg'}: {len(svg)} 文字, SHA-256 {digest}")


if __name__ == "__main__":
    main()
