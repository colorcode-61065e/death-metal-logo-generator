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
FONT_DIR = REPO_ROOT / "public" / "apps" / "death-metal-logo-generator" / "fonts" / "v1"

FONTS = {
    "Pirata One": FONT_DIR / "pirata-one" / "PirataOne-Regular.ttf",
    "New Rocker": FONT_DIR / "new-rocker" / "NewRocker-Regular.ttf",
    "UnifrakturMaguntia": FONT_DIR / "unifraktur-maguntia" / "UnifrakturMaguntia-Book.ttf",
    "Metal Mania": FONT_DIR / "metal-mania" / "MetalMania-Regular.ttf",
}
# 画面のフォントの id(src/features/death-metal-logo-generator/bundledFonts.ts)→ 上の名前
FONT_NAMES_BY_ID = {
    "pirata-one": "Pirata One",
    "new-rocker": "New Rocker",
    "unifraktur-maguntia": "UnifrakturMaguntia",
    "metal-mania": "Metal Mania",
}

# 計測の 3 つの文字列(画面の ?bench と同じ。src/features/death-metal-logo-generator/bench.ts)。
# 2026-12-07 の第 3 段階で "Jashin" / "JASHIN" から "indiviJewel" / "INDIVIJEWEL" に変えた
TEXTS = [
    ("indiviJewel", "Pirata One"),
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
