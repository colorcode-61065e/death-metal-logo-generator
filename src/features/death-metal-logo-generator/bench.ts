/**
 * The ?bench measurement: transfer sizes from Resource Timing, the time until the generator is
 * ready, and generation times for the 12 fixed conditions (the same as
 * tools/death-metal-logo-generator/bench.py). The result is Markdown for the report.
 */
import { FONT_BASE_PATH, findBundledFont, bundledFontUrl } from './bundledFonts'
import { layoutForText } from './layoutPreset'
import type { LogoGenerator, ReadyInfo } from './logoGenerator'
import type { GenerateParams, ResourceEntry } from './protocol'

// The same conditions as tools/death-metal-logo-generator/samples.py. Until 2026-12-07 the first
// two were 'Jashin' and 'JASHIN'. Until 2026-12-15 the first used Pirata One, which was the
// default font before the fonts moved to v2.
export const BENCH_TEXTS: readonly (readonly [string, string])[] = [
  ['indiviJewel', 'jolly-lodger'],
  ['INDIVIJEWEL', 'new-rocker'],
  ['INDIVI\nJEWEL\nKEYS', 'new-rocker'],
]
export const BENCH_BRUTALITIES = [0.5, 1.0] as const
export const BENCH_DRIPS = [0, 0.6] as const
export const BENCH_SEED = 7

export function benchCases(): GenerateParams[] {
  const cases: GenerateParams[] = []
  for (const [text, fontId] of BENCH_TEXTS) {
    const font = findBundledFont(fontId)!
    for (const brutality of BENCH_BRUTALITIES) {
      for (const drip of BENCH_DRIPS) {
        cases.push({
          text, font: { kind: 'bundled', id: font.id, url: bundledFontUrl(font) }, brutality, shape: 'wing',
          seed: BENCH_SEED, drip, thick: true, web: 0, ...layoutForText(text),
        })
      }
    }
  }
  return cases
}

export type ResourceCategory = 'pyodide' | 'package' | 'font' | 'app' | 'other'

export interface CategorizedResource extends ResourceEntry {
  readonly category: ResourceCategory
  /** The package name for 'package', the file name otherwise. */
  readonly label: string
}

export function categorize(entry: ResourceEntry, pageOrigin: string): CategorizedResource {
  const url = new URL(entry.name)
  const file = url.pathname.split('/').pop() ?? url.pathname
  if (url.hostname === 'cdn.jsdelivr.net' && url.pathname.startsWith('/pyodide/')) {
    if (file.endsWith('.whl')) return { ...entry, category: 'package', label: file.split('-')[0] }
    return { ...entry, category: 'pyodide', label: file }
  }
  if (url.origin === pageOrigin) {
    if (url.pathname.startsWith(FONT_BASE_PATH + '/')) return { ...entry, category: 'font', label: file }
    return { ...entry, category: 'app', label: file || '/' }
  }
  return { ...entry, category: 'other', label: url.host + url.pathname }
}

/** The same URL can appear in both the page's and the worker's timeline (the worker script). */
export function dedupe(entries: readonly ResourceEntry[]): ResourceEntry[] {
  const byName = new Map<string, ResourceEntry>()
  for (const entry of entries) {
    const known = byName.get(entry.name)
    if (known === undefined || entry.transferSize > known.transferSize) byName.set(entry.name, entry)
  }
  return [...byName.values()]
}

const kb = (bytes: number) => (bytes / 1024).toFixed(1)
const ms = (value: number) => value.toFixed(0)
const median = (values: readonly number[]) => {
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2
}

async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('')
}

export function transferTable(resources: readonly CategorizedResource[]): string[] {
  const order: ResourceCategory[] = ['pyodide', 'package', 'font', 'app', 'other']
  const names: Record<ResourceCategory, string> = {
    pyodide: 'Pyodide 本体', package: 'パッケージ', font: 'フォント', app: '自前のコード', other: 'その他',
  }
  const lines = [
    '| 区分 | 内訳 | 転送量 transferSize (KiB) | 圧縮後 encodedBodySize (KiB) | 展開後 decodedBodySize (KiB) |',
    '|---|---|---:|---:|---:|',
  ]
  const sum = (list: readonly CategorizedResource[], key: 'transferSize' | 'encodedBodySize' | 'decodedBodySize') =>
    list.reduce((total, entry) => total + entry[key], 0)
  for (const category of order) {
    const list = resources.filter(entry => entry.category === category)
    if (list.length === 0) continue
    const labels = new Map<string, CategorizedResource[]>()
    for (const entry of list) labels.set(entry.label, [...labels.get(entry.label) ?? [], entry])
    for (const [label, group] of [...labels].sort((a, b) => sum(b[1], 'transferSize') - sum(a[1], 'transferSize'))) {
      lines.push(`| ${names[category]} | ${label} | ${kb(sum(group, 'transferSize'))} | ${kb(sum(group, 'encodedBodySize'))} | ${kb(sum(group, 'decodedBodySize'))} |`)
    }
    lines.push(`| **${names[category]} 計** | ${list.length} 件 | **${kb(sum(list, 'transferSize'))}** | ${kb(sum(list, 'encodedBodySize'))} | ${kb(sum(list, 'decodedBodySize'))} |`)
  }
  lines.push(`| **合計** | ${resources.length} 件 | **${kb(sum(resources, 'transferSize'))}** | ${kb(sum(resources, 'encodedBodySize'))} | ${kb(sum(resources, 'decodedBodySize'))} |`)
  return lines
}

export interface BenchProgress {
  readonly done: number
  readonly total: number
}

export async function runBench(generator: LogoGenerator, info: ReadyInfo, repeat: number,
  onProgress: (progress: BenchProgress) => void): Promise<string> {
  const cases = benchCases()
  const rows: string[] = []
  const total = cases.length * repeat
  let done = 0
  for (const params of cases) {
    const python: number[] = []
    const roundTrip: number[] = []
    let hash = ''
    let svg = ''
    for (let i = 0; i < repeat; i++) {
      const outcome = await generator.generate(params)
      if (outcome.kind !== 'done') throw new Error(`Generation failed: ${JSON.stringify(outcome)}`)
      python.push(outcome.pythonMs)
      roundTrip.push(outcome.roundTripMs)
      if (i === 0) { svg = outcome.svg; hash = await sha256(svg) }
      else if (outcome.svg !== svg) hash += ' (2 回目以降で SVG が変化)'
      onProgress({ done: ++done, total })
    }
    const font = findBundledFont(params.font.kind === 'bundled' ? params.font.id : '')?.name ?? ''
    const later = (values: number[]) => values.length > 1 ? ms(median(values.slice(1))) : '-'
    rows.push(`| \`${params.text.replace(/\n/g, '\\n')}\` | ${font} | ${params.brutality.toFixed(1)} | ${params.drip} | ${ms(python[0])} | ${later(python)} | ${ms(roundTrip[0])} | ${later(roundTrip)} | \`${hash.slice(0, 12)}\`${hash.slice(64)} |`)
  }

  const workerEntries = await generator.resources()
  const pageEntries = (performance.getEntriesByType('resource') as PerformanceResourceTiming[]).map(entry => ({
    name: entry.name, transferSize: entry.transferSize, encodedBodySize: entry.encodedBodySize,
    decodedBodySize: entry.decodedBodySize, duration: entry.duration,
  }))
  const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined
  const documentEntry: ResourceEntry[] = navigation === undefined ? [] : [{
    name: location.origin + location.pathname, transferSize: navigation.transferSize,
    encodedBodySize: navigation.encodedBodySize, decodedBodySize: navigation.decodedBodySize, duration: navigation.duration,
  }]
  const resources = dedupe([...documentEntry, ...pageEntries, ...workerEntries]).map(entry => categorize(entry, location.origin))
  const wasm = resources.find(entry => entry.label === 'pyodide.asm.wasm')
  const cache = wasm === undefined ? '不明' : wasm.transferSize === 0 && wasm.decodedBodySize > 0 ? 'あり(キャッシュから読み込み)' : 'なし(ネットワークから取得)'

  const nav = navigator as Navigator & { deviceMemory?: number }
  const lines = [
    `## デスメタルロゴ作成アプリ ?bench の結果`,
    '',
    `- 日時: ${new Date().toISOString()}`,
    `- URL: ${location.origin}${location.pathname}`,
    `- User agent: ${navigator.userAgent}`,
    `- CPU スレッド数: ${navigator.hardwareConcurrency ?? '不明'} / メモリ: ${nav.deviceMemory !== undefined ? `${nav.deviceMemory} GB 以上` : '不明'}`,
    `- 版: ${Object.entries(info.versions).map(([k, v]) => `${k} ${v}`).join(' / ')}`,
    `- Pyodide 本体のキャッシュ: ${cache}`,
    '',
    '### 生成できるようになるまで',
    '',
    `- ページを開いてから準備完了まで: **${ms(info.readyAt)} ms**`,
    `- Worker 内の内訳: Pyodide 本体 ${ms(info.timings.runtimeMs)} ms / ` +
      Object.entries(info.timings.packagesMs).map(([name, value]) => `${name} ${ms(value)} ms`).join(' / ') +
      ` / モジュールと最初のフォント ${ms(info.timings.moduleMs)} ms(Worker 内の合計 ${ms(info.timings.totalMs)} ms)`,
    '',
    '### 転送量(Resource Timing)',
    '',
    ...transferTable(resources),
    '',
    '### 生成時間',
    '',
    `各条件 ${repeat} 回。「1 回目」はその条件で最初の生成(新しいフォントの取得を含むことがある)、「中央値」は 2 回目以降の中央値。` +
      '「Python 内」は generate_svg() の時間(Python の time.perf_counter)、「往復」は画面から Worker へ送ってから結果を受け取るまで。',
    '',
    '| 文字列 | フォント | ブルータル度 | 液だれ | Python 内 1 回目 (ms) | Python 内 中央値 (ms) | 往復 1 回目 (ms) | 往復 中央値 (ms) | SVG の SHA-256(先頭 12 桁) |',
    '|---|---|---|---|---:|---:|---:|---:|---|',
    ...rows,
  ]
  return lines.join('\n')
}
