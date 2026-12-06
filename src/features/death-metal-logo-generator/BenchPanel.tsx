import { useState } from 'react'
import { runBench, type BenchProgress } from './bench'
import type { LogoGenerator } from './logoGenerator'

/**
 * The ?bench panel (shown only when the URL has ?bench or ?bench=N, N = runs per condition).
 * It is a measurement tool for the site owner, so its text is not translated.
 */
export function BenchPanel({ generator, repeat, ready, running, onRunningChange }: {
  generator: LogoGenerator, repeat: number, ready: boolean, running: boolean, onRunningChange: (running: boolean) => void,
}) {
  const [progress, setProgress] = useState<BenchProgress | null>(null)
  const [report, setReport] = useState('')
  const [copied, setCopied] = useState(false)

  const start = async () => {
    const info = generator.info
    if (info === null) return
    onRunningChange(true)
    setReport('')
    setCopied(false)
    generator.cancelSchedule()
    try {
      setReport(await runBench(generator, info, repeat, setProgress))
    } catch (error) {
      setReport(`計測に失敗しました: ${error instanceof Error ? error.message : String(error)}`)
    } finally {
      onRunningChange(false)
    }
  }

  const copy = async () => {
    await navigator.clipboard.writeText(report)
    setCopied(true)
  }

  return <section className="dml-bench" aria-label="Benchmark">
    <h2>?bench</h2>
    <p>12 条件 × {repeat} 回の生成時間と、転送量・準備完了までの時間を測ります。2 回目(キャッシュあり)は、ページを再読み込みしてからもう一度測ってください。</p>
    <div className="dml-row">
      <button type="button" disabled={!ready || running} onClick={() => void start()}>計測を開始</button>
      {progress !== null && running && <span>{progress.done} / {progress.total}</span>}
      {report !== '' && <button type="button" onClick={() => void copy()}>{copied ? 'コピーしました' : '結果をコピー'}</button>}
    </div>
    {report !== '' && <textarea className="dml-bench-report" readOnly value={report} rows={16} data-testid="bench-report" />}
  </section>
}
