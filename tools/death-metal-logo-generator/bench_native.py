"""手元の Python(ネイティブ)で、ブラウザの ?bench と同じ 12 条件の生成時間を測る。

  - 各条件で generate_svg() を repeat 回呼び、1 回目と中央値を出す(1 回目にはフォントの読み込みなども含む)
  - 同じ入力とシードで同じ SVG が出るか(1 回目と 2 回目の SVG が同じか)を確かめる
  - SVG の SHA-256 を out/native_hashes.json に書く。ブラウザ(Pyodide)の ?bench が出す値と比べる

使い方(リポジトリのルートで):
  python tools/death-metal-logo-generator/bench_native.py [--repeat 5]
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

    rows, hashes = [], {}
    svg_dir = OUT_DIR / "native-svg"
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

    env = (f"Python {platform.python_version()} / {platform.system()} {platform.machine()} / "
           f"numpy {numpy.__version__} / scipy {scipy.__version__} / shapely {shapely.__version__} "
           f"(GEOS {'.'.join(map(str, shapely.geos_version))})")
    lines = [f"環境: {env}", "", "| 文字列 | フォント | ブルータル度 | 液だれ | 1 回目 (ms) | 2 回目以降の中央値 (ms) | 同じ SVG | SHA-256(先頭 12 桁) |",
             "|---|---|---|---|---|---|---|---|"]
    for t, f, b, d, first, med, same, h in rows:
        lines.append(f"| `{t}` | {f} | {b} | {d} | {first:.0f} | {med:.0f} | {'はい' if same else 'いいえ'} | `{h}` |")
    report = "\n".join(lines)
    print(report)
    (OUT_DIR / "bench_native.md").write_text(report + "\n", encoding="utf-8")
    (OUT_DIR / "native_hashes.json").write_text(json.dumps({"env": env, "hashes": hashes}, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
