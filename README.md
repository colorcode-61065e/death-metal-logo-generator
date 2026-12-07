# Death Metal Logo Generator (α)

文字列からデスメタル風のロゴを作る Web アプリです。画像生成 AI は使わず、フォントの輪郭を幾何処理で加工してロゴを作ります。処理は Python で書いていて、ブラウザ内の [Pyodide](https://pyodide.org/) で動かします。

A web app that turns text into a death-metal-style logo by geometric processing of font outlines — no image-generation AI. The generator is written in Python and runs in the browser with Pyodide.

- **アプリ:** https://dml.indivijewel.app/

> **アルファ版です。** 生成されるロゴの品質や機能はまだ改善中で、予告なく変わることがあります。

![サンプルロゴ「indiviJewel」](src/features/death-metal-logo-generator/sample/sample-logo.svg)

## できること

- 文字列(最大 3 行)、フォント、ブルータル度、外形、液だれ、シードを変えてロゴを生成する
- SVG / PNG で保存する
- 手元のフォント(.ttf / .otf)を持ち込んで使う。フォントはブラウザの中だけで使い、サーバーには送りません
- 日本語と英語の UI 切り替え

## しくみ

ロゴ生成は [`brutal_logo.py`](src/features/death-metal-logo-generator/python/brutal_logo.py) にまとめています。おおまかな流れは次のとおりです。

1. fontTools でフォントから文字の輪郭を取り出し、shapely のポリゴンにする
2. 外形(翼など)に合わせて文字を変形する
3. 横画を細くし、輪郭を荒らす
4. 文字をラスタライズして細線化(Zhang–Suen)し、画の端や外形に沿ってトゲの起点を決める
5. トゲや液だれのポリゴンを生やして文字と合成し、SVG にする

サーバー側の処理はなく、Python は Web Worker の中で動きます。設計上の主な判断は次のとおりです。

- **scikit-image を使わない:** Pyodide では依存の連鎖で読み込みが重くなるため、細線化を NumPy で実装し直しました。scikit-image と同じ判定表を使い、同じ入力から完全に同じ骨格になることを確認しています。
- **同じ入力とシードなら同じロゴ:** 乱数を輪郭の始点や頂点の順番に左右されない形にしたので、GEOS の版が違う手元の Python と Pyodide でも、ほぼ同じ形になります(12 条件で IoU 0.9999 以上)。
- **応答性:** 入力から 300 ms 待って生成し、生成中に来た要求は最新の 1 件だけ残します。Worker が落ちたときは作り直します。

検証と計測の記録は [docs/research/](docs/research/death-metal-logo-generator-pyodide-report.md) にあります(初回の転送量、準備完了までの時間、スマホ実機での生成時間など)。

## 技術構成

- Python(NumPy / SciPy / shapely / fontTools / Pillow)を Pyodide で実行
- React 19 / TypeScript / Vite、Web Worker
- Vitest
- Cloudflare Pages でホスティング

```
src/features/death-metal-logo-generator/
  python/brutal_logo.py   ロゴ生成(Python)
  logoWorker.ts           Pyodide を動かす Web Worker
  logoGenerator.ts        画面と Worker のやりとり
  DeathMetalLogoGeneratorPage.tsx
tools/death-metal-logo-generator/
  reference/              Python の試作
  pyodide/run.mjs         サイトと同じ Pyodide を Node で動かす検証用
```

## 開発

Node.js 24 を使います(`.node-version` を参照)。

```sh
npm ci
npm run dev    # 開発サーバー
npm test       # テスト
npm run lint
npm run build
```

Pyodide とパッケージは実行時に jsDelivr の CDN から読み込みます。`?bench` を付けて開くと計測パネルが出ます。

## ライセンス

- ソースコード: [MIT License](LICENSE)
- 同梱フォント(`public/fonts/`): SIL Open Font License 1.1。各フォルダの `OFL.txt` を参照してください。
- 実行時に読み込むソフトウェア(Pyodide、NumPy など)のライセンスは、アプリ内のクレジットに記載しています。
