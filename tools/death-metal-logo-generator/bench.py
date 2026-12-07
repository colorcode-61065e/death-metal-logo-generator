"""ブラウザの ?bench と同じ 12 条件で、生成時間と SVG の SHA-256 を出す。

  - 各条件で generate_svg() を repeat 回呼び、1 回目と中央値を出す(1 回目にはフォントの読み込みなども含む)
  - 同じ入力とシードで同じ SVG が出るか(1 回目と 2 回目以降の SVG が同じか)を確かめる
  - 結果は out/bench_<環境>.md、SHA-256 は out/hashes_<環境>.json、SVG は out/svg-<環境>/ に書く。
    環境は、手元の Python なら native、Pyodide(pyodide/run.mjs)なら pyodide

使い方(リポジトリのルートで):
  サイトと同じ Pyodide で: node tools/death-metal-logo-generator/pyodide/run.mjs tools/death-metal-logo-generator/bench.py [--repeat 5]
  手元の Python で:         python tools/death-metal-logo-generator/bench.py [--repeat 5]
Pyodide で出した SHA-256 は、サイトの ?bench の SHA-256 と一致する。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time

import numpy
import scipy
import shapely

import samples

new = samples.import_module()
OUT_DIR = samples.TOOLS_DIR / "out"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=5)
    args = ap.parse_args()

    env_name = "pyodide" if sys.platform == "emscripten" else "native"
    rows, hashes = [], {}
    svg_dir = OUT_DIR / f"svg-{env_name}"
    svg_dir.mkdir(parents=True, exist_ok=True)
    for i, (text, font, b, drip) in enumerate(samples.cases()):
        kw = dict(brutality=b, shape=samples.SHAPE, seed=samples.SEED, drip=drip, **samples.layout_for(text))
        times, svgs = [], []
        for _ in range(max(2, args.repeat)):
            t0 = time.perf_counter()
            svgs.append(new.generate_svg(text, str(samples.FONTS[font]), **kw))
            times.append((time.perf_counter() - t0) * 1000)
        key = f"{samples.label(text)}|{font}|{b}|{drip}"
        digest = hashlib.sha256(svgs[0].encode("utf-8")).hexdigest()
        hashes[key] = digest
        (svg_dir / f"case{i:02d}.svg").write_text(svgs[0], encoding="utf-8")
        rows.append((samples.label(text), font, b, drip, times[0], statistics.median(times[1:]),
                     all(s == svgs[0] for s in svgs), digest[:12]))

    env = (f"{env_name}: Python {platform.python_version()} / {platform.system()} {platform.machine()} / "
           f"numpy {numpy.__version__} / scipy {scipy.__version__} / shapely {shapely.__version__} "
           f"(GEOS {'.'.join(map(str, shapely.geos_version))})")
    lines = [f"環境: {env}", "", "| 文字列 | フォント | ブルータル度 | 液だれ | 1 回目 (ms) | 2 回目以降の中央値 (ms) | 同じ SVG | SHA-256(先頭 12 桁) |",
             "|---|---|---|---|---|---|---|---|"]
    for t, f, b, d, first, med, same, h in rows:
        lines.append(f"| `{t}` | {f} | {b} | {d} | {first:.0f} | {med:.0f} | {'はい' if same else 'いいえ'} | `{h}` |")
    report = "\n".join(lines)
    print(report)
    (OUT_DIR / f"bench_{env_name}.md").write_text(report + "\n", encoding="utf-8")
    (OUT_DIR / f"hashes_{env_name}.json").write_text(json.dumps({"env": env, "hashes": hashes}, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
