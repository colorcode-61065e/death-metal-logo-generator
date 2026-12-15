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

## 技術構成

- Python(NumPy / SciPy / shapely / fontTools / Pillow)を Pyodide で実行
- React 19 / TypeScript / Vite、Web Worker
- Vitest
- Cloudflare Workers の静的アセットで配信(設定は `wrangler.jsonc`)。ビルドした `dist/` をそのまま配信し、ファイルのないパスには `index.html` を返す(SPA)
- main にマージすると、Cloudflare Workers Builds(Git 連携)で自動デプロイされる。PR のブランチではプレビューが作られる
- フォントのキャッシュ期間は `public/_headers` で指定

```
src/features/death-metal-logo-generator/
  python/brutal_logo.py   ロゴ生成(Python)
  logoWorker.ts           Pyodide を動かす Web Worker
  logoGenerator.ts        画面と Worker のやりとり
  DeathMetalLogoGeneratorPage.tsx
tools/death-metal-logo-generator/
  reference/              Python の試作
  pyodide/run.mjs         サイトと同じ Pyodide を Node で動かす検証用
  bench.py                ?bench と同じ 12 条件の計測と SHA-256
  make_sample_logo.py     見本のロゴを作り直す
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

### ベンチ

`tools/death-metal-logo-generator/pyodide/run.mjs` は、サイトと同じ Pyodide を Node で動かすためのものです。手元で出したロゴがサイトと同じになります(手元の Python では GEOS の版が違い、少しずれます)。Node だけで動き、Python の環境は要りません。

リポジトリのルートで実行します(PowerShell の例)。

```powershell
node tools\death-metal-logo-generator\pyodide\run.mjs tools\death-metal-logo-generator\bench.py
```

- 初回は Pyodide とパッケージ(約 25 MiB)を jsDelivr から `tools/death-metal-logo-generator/.pyodide-cache/` に取得します(Git の管理外)。
- 結果は `tools/death-metal-logo-generator/out/` に出ます(`bench_pyodide.md`、`hashes_pyodide.json`、`svg-pyodide/`)。

12 条件の SVG の SHA-256(先頭 12 桁)は次のとおりです。サイトを `?bench` 付きで開いたときの値と一致します(2026-12-15 に Linux の Node で確認。フォントを入れ替える前の 12 個は、Windows の Node でも同じ値でした)。

| 文字列 | フォント | ブルータル度 | 液だれ | SHA-256(先頭 12 桁) |
|---|---|---|---|---|
| `indiviJewel` | Jolly Lodger | 0.5 | 0.0 | `623f741f9123` |
| `indiviJewel` | Jolly Lodger | 0.5 | 0.6 | `af10784a81c7` |
| `indiviJewel` | Jolly Lodger | 1.0 | 0.0 | `52dd62e7dc6d` |
| `indiviJewel` | Jolly Lodger | 1.0 | 0.6 | `29e8f298fc71` |
| `INDIVIJEWEL` | New Rocker | 0.5 | 0.0 | `8f83a5414d99` |
| `INDIVIJEWEL` | New Rocker | 0.5 | 0.6 | `0d8880f5de1e` |
| `INDIVIJEWEL` | New Rocker | 1.0 | 0.0 | `31c17f0d07ae` |
| `INDIVIJEWEL` | New Rocker | 1.0 | 0.6 | `c59aaad141f5` |
| `INDIVI\nJEWEL\nKEYS` | New Rocker | 0.5 | 0.0 | `ea4f583142aa` |
| `INDIVI\nJEWEL\nKEYS` | New Rocker | 0.5 | 0.6 | `0120277bc2f9` |
| `INDIVI\nJEWEL\nKEYS` | New Rocker | 1.0 | 0.0 | `98ab3898f52a` |
| `INDIVI\nJEWEL\nKEYS` | New Rocker | 1.0 | 0.6 | `8c3ff13e2642` |

`brutal_logo.py`、`defaultSettings.json`、同梱フォント、Pyodide の版のどれかを変えると、この値は変わります。そのときは、この表と見本のロゴを一緒に更新してください。見本のロゴ(`src/features/death-metal-logo-generator/sample/` の `sample-logo.svg` と `sample-logo.json`)は次のコマンドで作り直します。

```powershell
node tools\death-metal-logo-generator\pyodide\run.mjs tools\death-metal-logo-generator\make_sample_logo.py
```

## ライセンス

- ソースコード: [MIT License](LICENSE)
- 同梱フォント(`public/fonts/`): SIL Open Font License 1.1。各フォルダの `OFL.txt` を参照してください。ファイルは [google/fonts](https://github.com/google/fonts) の `ofl/` から加工せずに持ってきたものです。Grenze ExtraBold だけは google/fonts に可変フォントしかないので、作者のリポジトリ([Omnibus-Type/Grenze](https://github.com/Omnibus-Type/Grenze) の `fonts/ttf`)のファイルを使っています。
- 実行時に読み込むソフトウェア(Pyodide、NumPy など)のライセンスは、アプリ内のクレジットに記載しています。
