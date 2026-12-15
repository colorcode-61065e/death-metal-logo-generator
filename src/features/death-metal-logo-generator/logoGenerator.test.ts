import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LogoGenerator, type GenerationOutcome, type GeneratorState, type WorkerLike } from './logoGenerator'
import type { FromWorker, GenerateParams, ToWorker } from './protocol'

class FakeWorker implements WorkerLike {
  sent: ToWorker[] = []
  terminated = false
  onmessage: ((event: MessageEvent<FromWorker>) => void) | null = null
  onerror: ((event: ErrorEvent) => void) | null = null
  onmessageerror: ((event: MessageEvent) => void) | null = null
  postMessage(message: ToWorker) { this.sent.push(message) }
  terminate() { this.terminated = true }
  reply(message: FromWorker) { this.onmessage?.({ data: message } as MessageEvent<FromWorker>) }
  generations() { return this.sent.filter(m => m.type === 'generate') as Extract<ToWorker, { type: 'generate' }>[] }
  ready() {
    this.reply({ type: 'ready', timings: { runtimeMs: 1, packagesMs: {}, moduleMs: 1, totalMs: 2 }, versions: {} })
  }
  finish(id: number, svg = `<svg id="${id}"/>`) {
    this.reply({ type: 'result', id, svg, missing: [], pythonMs: 5, workerMs: 6 })
  }
}

const params = (text: string): GenerateParams => ({
  text, font: { kind: 'bundled', id: 'jolly-lodger', url: '/font.ttf' }, brutality: 0.5, shape: 'wing', seed: 1, drip: 0, thick: true, web: 0,
  textWidth: 0.68, fill: 0.42, height: 640,
})

let workers: FakeWorker[]
let states: GeneratorState[]
let generator: LogoGenerator

beforeEach(() => {
  vi.useFakeTimers()
  workers = []
  states = []
  generator = new LogoGenerator(() => { const w = new FakeWorker(); workers.push(w); return w }, {
    initialFontUrl: '/font.ttf', onState: s => states.push(s), timeoutMs: 1000, now: () => Date.now(),
  })
  generator.start()
})

afterEach(() => { vi.useRealTimers() })

describe('LogoGenerator', () => {
  it('initializes the worker and waits for ready before generating', async () => {
    const outcome = generator.generate(params('A'))
    expect(workers[0].sent[0]).toEqual({ type: 'init', initialFontUrl: '/font.ttf' })
    expect(workers[0].generations()).toHaveLength(0)
    workers[0].ready()
    expect(workers[0].generations()).toHaveLength(1)
    workers[0].finish(workers[0].generations()[0].id)
    await expect(outcome).resolves.toMatchObject({ kind: 'done', svg: expect.stringContaining('<svg') })
  })

  it('keeps only the latest request while one is running, and discards the stale result', async () => {
    workers[0].ready()
    const first = generator.generate(params('A'))
    const second = generator.generate(params('B'))
    const third = generator.generate(params('C'))
    await expect(second).resolves.toEqual({ kind: 'superseded' })
    expect(workers[0].generations().map(m => m.params.text)).toEqual(['A'])

    workers[0].finish(workers[0].generations()[0].id)
    await expect(first).resolves.toEqual({ kind: 'superseded' })
    expect(workers[0].generations().map(m => m.params.text)).toEqual(['A', 'C'])

    workers[0].finish(workers[0].generations()[1].id)
    await expect(third).resolves.toMatchObject({ kind: 'done' })
  })

  it('waits for a quiet period before requesting, and reports only the last scheduled request', async () => {
    workers[0].ready()
    const outcomes: GenerationOutcome[] = []
    generator.schedule(params('A'), o => outcomes.push(o))
    vi.advanceTimersByTime(200)
    generator.schedule(params('AB'), o => outcomes.push(o))
    vi.advanceTimersByTime(299)
    expect(workers[0].generations()).toHaveLength(0)
    vi.advanceTimersByTime(1)
    expect(workers[0].generations().map(m => m.params.text)).toEqual(['AB'])
    workers[0].finish(workers[0].generations()[0].id)
    await vi.waitFor(() => expect(outcomes).toHaveLength(1))
    expect(outcomes[0]).toMatchObject({ kind: 'done' })
  })

  it('reports a crash, rejects work until restarted, and sends the user font to the new worker', async () => {
    workers[0].ready()
    const font = new Uint8Array([0, 1, 0, 0, 9, 9, 9, 9, 9, 9, 9, 9]).buffer
    const fontSet = generator.setUserFont(font)
    const setId = (workers[0].sent.find(m => m.type === 'set-user-font') as { id: number }).id
    workers[0].reply({ type: 'user-font-set', id: setId })
    await expect(fontSet).resolves.toEqual({ ok: true })

    const running = generator.generate(params('A'))
    workers[0].reply({ type: 'error', id: workers[0].generations()[0].id, kind: 'generate', message: 'RangeError: Out of memory', fatal: true })
    await expect(running).resolves.toEqual({ kind: 'crashed', message: 'RangeError: Out of memory' })
    expect(workers[0].terminated).toBe(true)
    expect(states.at(-1)).toEqual({ status: 'crashed', message: 'RangeError: Out of memory' })
    await expect(generator.generate(params('B'))).resolves.toMatchObject({ kind: 'crashed' })

    generator.restart()
    expect(workers).toHaveLength(2)
    expect(workers[1].sent.map(m => m.type)).toEqual(['init', 'set-user-font'])
    workers[1].ready()
    const again = generator.generate(params('C'))
    workers[1].finish(workers[1].generations()[0].id)
    await expect(again).resolves.toMatchObject({ kind: 'done' })
  })

  it('treats an uncaught worker error and a missing answer as crashes', async () => {
    workers[0].ready()
    const running = generator.generate(params('A'))
    workers[0].onerror?.({ message: 'Uncaught RuntimeError: memory access out of bounds' } as ErrorEvent)
    await expect(running).resolves.toMatchObject({ kind: 'crashed' })

    generator.restart()
    workers[1].ready()
    const silent = generator.generate(params('B'))
    vi.advanceTimersByTime(1000)
    await expect(silent).resolves.toEqual({ kind: 'crashed', message: 'The generator did not answer in time.' })
  })

  it('keeps the worker after a recoverable error', async () => {
    workers[0].ready()
    const running = generator.generate(params('A'))
    workers[0].reply({ type: 'error', id: workers[0].generations()[0].id, kind: 'font', message: 'TTLibError: Not a TrueType or OpenType font', fatal: false })
    await expect(running).resolves.toEqual({ kind: 'error', errorKind: 'font', message: 'TTLibError: Not a TrueType or OpenType font' })
    expect(workers[0].terminated).toBe(false)
    expect(states.at(-1)).toEqual({ status: 'ready' })
  })

  it('ignores messages from a replaced worker', async () => {
    workers[0].ready()
    generator.restart()
    const outcome = generator.generate(params('A'))
    workers[0].ready()
    expect(workers[1].generations()).toHaveLength(0)
    workers[1].ready()
    workers[1].finish(workers[1].generations()[0].id)
    await expect(outcome).resolves.toMatchObject({ kind: 'done' })
  })
})
