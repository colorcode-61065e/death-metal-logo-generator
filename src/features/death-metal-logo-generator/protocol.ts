/** Messages between the page and the generator Web Worker. */

export const LOGO_SHAPES = ['wing', 'trapezoid', 'diamond', 'circle'] as const
export type LogoShape = typeof LOGO_SHAPES[number]

export type FontSource =
  | { readonly kind: 'bundled', readonly id: string, readonly url: string }
  | { readonly kind: 'user' }

export interface GenerateParams {
  readonly text: string
  readonly font: FontSource
  readonly brutality: number
  readonly shape: LogoShape
  readonly seed: number
  readonly drip: number
  /** Whether the few large, mirrored spikes are grown. */
  readonly thick: boolean
  /** Amount of thin threads between parts of the logo, 0..1. 0 draws none. */
  readonly web: number
  readonly textWidth: number
  readonly fill: number
  readonly height: number
}

export type ToWorker =
  | { readonly type: 'init', readonly initialFontUrl: string }
  | { readonly type: 'generate', readonly id: number, readonly params: GenerateParams }
  | { readonly type: 'set-user-font', readonly id: number, readonly bytes: ArrayBuffer }
  | { readonly type: 'resources', readonly id: number }

/** Loading steps, in order. 'package' repeats once per Python package. */
export type LoadStep = 'runtime' | 'package' | 'module'
/** The number of load steps the page shows (runtime, packages, module). */
export const LOAD_STEP_COUNT = 3

export interface LoadTimings {
  readonly runtimeMs: number
  readonly packagesMs: Readonly<Record<string, number>>
  readonly moduleMs: number
  readonly totalMs: number
}

export interface ResourceEntry {
  readonly name: string
  readonly transferSize: number
  readonly encodedBodySize: number
  readonly decodedBodySize: number
  readonly duration: number
}

export type FromWorker =
  | { readonly type: 'progress', readonly step: LoadStep, readonly index: number, readonly total: number, readonly detail: string }
  | { readonly type: 'ready', readonly timings: LoadTimings, readonly versions: Readonly<Record<string, string>> }
  | { readonly type: 'result', readonly id: number, readonly svg: string, readonly missing: readonly string[], readonly pythonMs: number, readonly workerMs: number }
  | { readonly type: 'no-glyphs', readonly id: number, readonly missing: readonly string[] }
  | { readonly type: 'user-font-set', readonly id: number }
  | { readonly type: 'resources', readonly id: number, readonly entries: readonly ResourceEntry[] }
  /** fatal: the Python runtime can no longer be used and the worker has to be replaced. */
  | { readonly type: 'error', readonly id: number | null, readonly kind: 'font' | 'generate' | 'init', readonly message: string, readonly fatal: boolean }
