"""検証・計測スクリプトで共通に使う見本の条件。

画面(src/features/death-metal-logo-generator/layoutPreset.ts)と同じ規則で、行数から文字の配置を決める。
"""
from __future__ import annotations

import sys
from pathlib import Path

# Windows でリダイレクトしたときなど、標準出力が UTF-8 でなくても表を書き出せるようにする
if (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
    sys.stdout.reconfigure(errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parents[1]
MODULE_DIR = REPO_ROOT / "src" / "features" / "death-metal-logo-generator" / "python"
REFERENCE_DIR = TOOLS_DIR / "reference"
FONT_DIR = REPO_ROOT / "public" / "fonts" / "v2"

FONTS = {
    "Jolly Lodger": FONT_DIR / "jolly-lodger" / "JollyLodger-Regular.ttf",
    "Caesar Dressing": FONT_DIR / "caesar-dressing" / "CaesarDressing-Regular.ttf",
    "Mouse Memoirs": FONT_DIR / "mouse-memoirs" / "MouseMemoirs-Regular.ttf",
    "Amarante": FONT_DIR / "amarante" / "Amarante-Regular.ttf",
    "New Rocker": FONT_DIR / "new-rocker" / "NewRocker-Regular.ttf",
    "Metal Mania": FONT_DIR / "metal-mania" / "MetalMania-Regular.ttf",
    "Caveat Brush": FONT_DIR / "caveat-brush" / "CaveatBrush-Regular.ttf",
    "Germania One": FONT_DIR / "germania-one" / "GermaniaOne-Regular.ttf",
    "Lacquer": FONT_DIR / "lacquer" / "Lacquer-Regular.ttf",
    "Girassol": FONT_DIR / "girassol" / "Girassol-Regular.ttf",
    "Grenze ExtraBold": FONT_DIR / "grenze" / "Grenze-ExtraBold.ttf",
    "Covered By Your Grace": FONT_DIR / "covered-by-your-grace" / "CoveredByYourGrace.ttf",
}
# 画面のフォントの id(src/features/death-metal-logo-generator/bundledFonts.ts)→ 上の名前
FONT_NAMES_BY_ID = {
    "jolly-lodger": "Jolly Lodger",
    "caesar-dressing": "Caesar Dressing",
    "mouse-memoirs": "Mouse Memoirs",
    "amarante": "Amarante",
    "new-rocker": "New Rocker",
    "metal-mania": "Metal Mania",
    "caveat-brush": "Caveat Brush",
    "germania-one": "Germania One",
    "lacquer": "Lacquer",
    "girassol": "Girassol",
    "grenze": "Grenze ExtraBold",
    "covered-by-your-grace": "Covered By Your Grace",
}

# 計測の 3 つの文字列(画面の ?bench と同じ。src/features/death-metal-logo-generator/bench.ts)。
# 2026-12-07 の第 3 段階で "Jashin" / "JASHIN" から "indiviJewel" / "INDIVIJEWEL" に変えた。
# 2026-12-15 にフォントを v2 に入れ替え、1 つ目のフォントを Pirata One(それまでの既定)から
# Jolly Lodger(新しい既定)に変えた
TEXTS = [
    ("indiviJewel", "Jolly Lodger"),
    ("INDIVIJEWEL", "New Rocker"),
    ("INDIVI\nJEWEL\nKEYS", "New Rocker"),
]
BRUTALITIES = (0.5, 1.0)
DRIPS = (0.0, 0.6)
SHAPE = "wing"
SEED = 7

# 行数 → (text_width, fill, height)。1 行と 3 行が基準で、2 行はその中間、4 行以上は 3 行と同じ
PRESETS = {1: (0.68, 0.42, 640.0), 2: (0.65, 0.52, 730.0), 3: (0.62, 0.62, 820.0)}


def layout_for(text: str) -> dict:
    lines = max(1, min(3, sum(1 for line in text.split("\n") if line.strip())))
    text_width, fill, height = PRESETS[lines]
    return {"text_width": text_width, "fill": fill, "height": height}


def cases():
    """(文字列, フォント名, ブルータル度, 液だれ) の 12 条件"""
    for text, font in TEXTS:
        for b in BRUTALITIES:
            for d in DRIPS:
                yield text, font, b, d


def label(text: str) -> str:
    return text.replace("\n", "\\n")


def import_module():
    """配信用モジュール brutal_logo を読み込む"""
    sys.path.insert(0, str(MODULE_DIR))
    import brutal_logo  # noqa: E402

    return brutal_logo


def import_reference():
    """試作 brutal_logo_poc を読み込む(scikit-image が必要)"""
    sys.path.insert(0, str(REFERENCE_DIR))
    import brutal_logo_poc  # noqa: E402

    return brutal_logo_poc
