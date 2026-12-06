/**
 * The page's side of the generator worker.
 *
 * - One generation runs at a time. A request that arrives while one is running waits; only the
 *   latest waiting request is kept, and it runs when the current one finishes. Requests it replaces
 *   end as 'superseded', and so does the running one when a newer request is waiting: its result
 *   would already be out of date.
 * - schedule() waits debounceMs after the last call before requesting (slider drags).
 * - If the worker dies (an uncaught error, out of memory, a fatal Pyodide error, or no answer
 *   within timeoutMs) it is terminated and the generator reports 'crashed'. restart() builds a new
 *   worker; a font the user brought is sent to it again.
 */
import type { FromWorker, GenerateParams, LoadStep, LoadTimings, ResourceEntry, ToWorker } from './protocol'

export type GenerationOutcome =
  | { readonly kind: 'done', readonly svg: string, readonly missing: readonly string[], readonly pythonMs: number, readonly workerMs: number, readonly roundTripMs: number }
  | { readonly kind: 'no-glyphs', readonly missing: readonly string[] }
  | { readonly kind: 'error', readonly errorKind: 'font' | 'generate', readonly message: string }
  | { readonly kind: 'superseded' }
  | { readonly kind: 'crashed', readonly message: string }

export type GeneratorState =
  | { readonly status: 'loading', readonly step: LoadStep, readonly index: number, readonly total: number, readonly detail: string }
  | { readonly status: 'ready' }
  | { readonly status: 'generating' }
  | { readonly status: 'crashed', readonly message: string }

export interface ReadyInfo {
  /** performance.now() on the page when the worker reported ready (time since the page opened). */
  readonly readyAt: number
  readonly timings: LoadTimings
  readonly versions: Readonly<Record<string, string>>
}

export interface WorkerLike {
  postMessage(message: ToWorker, transfer?: Transferable[]): void
  terminate(): void
  onmessage: ((event: MessageEvent<FromWorker>) => void) | null
  onerror: ((event: ErrorEvent) => void) | null
  onmessageerror: ((event: MessageEvent) => void) | null
}

export interface LogoGeneratorOptions {
  readonly initialFontUrl: string
  readonly onState: (state: GeneratorState) => void
  readonly onReady?: (info: ReadyInfo) => void
  readonly debounceMs?: number
  readonly timeoutMs?: number
  readonly now?: () => number
  readonly setTimer?: (callback: () => void, ms: number) => unknown
  readonly clearTimer?: (handle: unknown) => void
}

interface Waiting {
  readonly params: GenerateParams
  readonly resolve: (outcome: GenerationOutcome) => void
}

interface Running extends Waiting {
  readonly id: number
  readonly sentAt: number
  readonly timer: unknown
}

type OtherReply = (message: FromWorker | { type: 'crashed', message: string }) => void

export class LogoGenerator {
  private worker: WorkerLike | null = null
  private ready = false
  private crashed = false
  private nextId = 1
  private running: Running | null = null
  private waiting: Waiting | null = null
  private others = new Map<number, OtherReply>()
  private userFont: ArrayBuffer | null = null
  private debounceTimer: unknown = null
  private readyInfo: ReadyInfo | null = null
  private readonly createWorker: () => WorkerLike
  private readonly options: LogoGeneratorOptions
  private readonly now: () => number
  private readonly setTimer: (callback: () => void, ms: number) => unknown
  private readonly clearTimer: (handle: unknown) => void

  constructor(createWorker: () => WorkerLike, options: LogoGeneratorOptions) {
    this.createWorker = createWorker
    this.options = options
    this.now = options.now ?? (() => performance.now())
    this.setTimer = options.setTimer ?? ((callback, ms) => setTimeout(callback, ms))
    this.clearTimer = options.clearTimer ?? (handle => clearTimeout(handle as ReturnType<typeof setTimeout>))
  }

  /** The first ready report of the current worker, if it has become ready. */
  get info(): ReadyInfo | null { return this.readyInfo }

  start() {
    this.worker?.terminate()
    this.ready = false
    this.crashed = false
    this.readyInfo = null
    const worker = this.createWorker()
    this.worker = worker
    worker.onmessage = event => { if (this.worker === worker) this.receive(event.data) }
    worker.onerror = event => {
      event.preventDefault?.()
      if (this.worker === worker) this.crash(event.message || 'The worker stopped with an error.')
    }
    worker.onmessageerror = () => { if (this.worker === worker) this.crash('A message from the worker could not be read.') }
    worker.postMessage({ type: 'init', initialFontUrl: this.options.initialFontUrl })
    if (this.userFont !== null) this.sendUserFont(this.userFont)
  }

  restart() { this.start() }

  dispose() {
    this.cancelSchedule()
    this.worker?.terminate()
    this.worker = null
    this.finishAll({ kind: 'superseded' }, 'The generator was closed.')
  }

  /** Request a generation after debounceMs of quiet. Superseded outcomes are not reported. */
  schedule(params: GenerateParams, onOutcome: (outcome: GenerationOutcome) => void, delayMs = this.options.debounceMs ?? 300) {
    this.cancelSchedule()
    this.debounceTimer = this.setTimer(() => {
      this.debounceTimer = null
      void this.generate(params).then(outcome => { if (outcome.kind !== 'superseded') onOutcome(outcome) })
    }, delayMs)
  }

  cancelSchedule() {
    if (this.debounceTimer !== null) this.clearTimer(this.debounceTimer)
    this.debounceTimer = null
  }

  generate(params: GenerateParams): Promise<GenerationOutcome> {
    return new Promise(resolve => {
      if (this.crashed || this.worker === null) {
        resolve({ kind: 'crashed', message: 'The generator is not running.' })
        return
      }
      this.waiting?.resolve({ kind: 'superseded' })
      this.waiting = { params, resolve }
      this.pump()
    })
  }

  /** Keep the bytes and hand a copy to the worker; they are sent again after a restart. */
  setUserFont(bytes: ArrayBuffer): Promise<{ ok: true } | { ok: false, message: string }> {
    this.userFont = bytes.slice(0)
    return this.sendUserFont(this.userFont)
  }

  resources(): Promise<readonly ResourceEntry[]> {
    return new Promise((resolve, reject) => {
      if (this.worker === null || this.crashed) { reject(new Error('The generator is not running.')); return }
      const id = this.nextId++
      this.others.set(id, reply => {
        if (reply.type === 'resources') resolve(reply.entries)
        else reject(new Error(reply.type === 'crashed' ? reply.message : 'Unexpected reply.'))
      })
      this.worker.postMessage({ type: 'resources', id })
    })
  }

  private sendUserFont(bytes: ArrayBuffer): Promise<{ ok: true } | { ok: false, message: string }> {
    return new Promise(resolve => {
      if (this.worker === null || this.crashed) { resolve({ ok: false, message: 'The generator is not running.' }); return }
      const id = this.nextId++
      this.others.set(id, reply => {
        if (reply.type === 'user-font-set') resolve({ ok: true })
        else resolve({ ok: false, message: reply.type === 'error' || reply.type === 'crashed' ? reply.message : 'Unexpected reply.' })
      })
      const copy = bytes.slice(0)
      this.worker.postMessage({ type: 'set-user-font', id, bytes: copy }, [copy])
    })
  }

  private pump() {
    if (!this.ready || this.running !== null || this.waiting === null || this.worker === null) return
    const { params, resolve } = this.waiting
    this.waiting = null
    const id = this.nextId++
    const timer = this.setTimer(() => {
      if (this.running?.id === id) this.crash('The generator did not answer in time.')
    }, this.options.timeoutMs ?? 120_000)
    this.running = { id, params, resolve, sentAt: this.now(), timer }
    this.options.onState({ status: 'generating' })
    this.worker.postMessage({ type: 'generate', id, params })
  }

  private finishRunning(outcome: GenerationOutcome) {
    const running = this.running
    if (running === null) return
    this.clearTimer(running.timer)
    this.running = null
    // A newer request is waiting, so this result is already out of date.
    running.resolve(this.waiting !== null ? { kind: 'superseded' } : outcome)
    if (this.waiting === null) this.options.onState({ status: 'ready' })
    this.pump()
  }

  private receive(message: FromWorker) {
    switch (message.type) {
      case 'progress':
        this.options.onState({ status: 'loading', step: message.step, index: message.index, total: message.total, detail: message.detail })
        return
      case 'ready':
        this.ready = true
        this.readyInfo = { readyAt: this.now(), timings: message.timings, versions: message.versions }
        this.options.onState({ status: 'ready' })
        this.options.onReady?.(this.readyInfo)
        this.pump()
        return
      case 'result':
        if (this.running?.id !== message.id) return
        this.finishRunning({
          kind: 'done', svg: message.svg, missing: message.missing, pythonMs: message.pythonMs,
          workerMs: message.workerMs, roundTripMs: this.now() - this.running.sentAt,
        })
        return
      case 'no-glyphs':
        if (this.running?.id === message.id) this.finishRunning({ kind: 'no-glyphs', missing: message.missing })
        return
      case 'error':
        if (message.fatal) { this.crash(message.message); return }
        if (message.id !== null && this.running?.id === message.id) {
          this.finishRunning({ kind: 'error', errorKind: message.kind === 'font' ? 'font' : 'generate', message: message.message })
          return
        }
        break
    }
    if ('id' in message && message.id !== null) {
      const reply = this.others.get(message.id)
      this.others.delete(message.id)
      reply?.(message)
    }
  }

  private crash(message: string) {
    this.worker?.terminate()
    this.crashed = true
    this.ready = false
    this.finishAll({ kind: 'crashed', message }, message)
    this.options.onState({ status: 'crashed', message })
  }

  private finishAll(outcome: GenerationOutcome, message: string) {
    if (this.running !== null) {
      this.clearTimer(this.running.timer)
      this.running.resolve(outcome)
      this.running = null
    }
    this.waiting?.resolve(outcome)
    this.waiting = null
    for (const reply of this.others.values()) reply({ type: 'crashed', message })
    this.others.clear()
  }
}
