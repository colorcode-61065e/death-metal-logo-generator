/**
 * The Web Worker that runs the logo generator (Python) on Pyodide. Python never runs on the page's
 * main thread. Pyodide comes from the jsDelivr CDN at a fixed version; it is not an npm dependency.
 * Pyodide requires a module worker (see vite.config.ts worker.format).
 */
import brutalLogoSource from './python/brutal_logo.py?raw'
import { LOAD_STEP_COUNT, type FromWorker, type GenerateParams, type LoadTimings, type ResourceEntry, type ToWorker } from './protocol'
import type { PyodideApi, PyodideModule } from './pyodideTypes'
import { PYODIDE_INDEX_URL, PYODIDE_VERSION } from './pyodideVersion'

// Loaded with a single loadPackage call: Pyodide then downloads all the wheels (and their
// dependencies) in parallel. Names are the keys of pyodide-lock.json for this version.
const PACKAGES = ['numpy', 'scipy', 'shapely', 'pillow', 'fonttools']

const MODULE_DIR = '/home/pyodide/dml'
const FONT_DIR = '/home/pyodide/dml-fonts'
const USER_FONT_PATH = `${FONT_DIR}/user-font`

interface WorkerScope {
  postMessage(message: FromWorker): void
  addEventListener(type: 'message', listener: (event: MessageEvent<ToWorker>) => void): void
}
const scope = self as unknown as WorkerScope
const post = (message: FromWorker) => scope.postMessage(message)

// The glue between JSON messages and the Python module. generate_svg is timed inside Python.
const GLUE = `
import json, sys, time
sys.path.insert(0, ${JSON.stringify(MODULE_DIR)})
import brutal_logo

def _dml_generate(args_json):
    a = json.loads(args_json)
    try:
        missing = brutal_logo.missing_characters(a["text"], a["font_path"])
    except Exception as e:  # 壊れたフォント、対応していない形式など
        return json.dumps({"status": "bad-font", "message": f"{type(e).__name__}: {e}"})
    if not any(not ch.isspace() and ch not in missing for ch in a["text"]):
        return json.dumps({"status": "no-glyphs", "missing": missing})
    t0 = time.perf_counter()
    svg = brutal_logo.generate_svg(
        a["text"], a["font_path"], brutality=a["brutality"], shape=a["shape"], seed=a["seed"], drip=a["drip"],
        thick=a["thick"], web=a["web"],
        text_width=a["text_width"], fill=a["fill"], height=a["height"])
    ms = (time.perf_counter() - t0) * 1000
    return json.dumps({"status": "ok", "svg": svg, "missing": missing, "python_ms": ms})

def _dml_versions():
    import numpy, scipy, shapely, PIL, fontTools
    return json.dumps({
        "python": sys.version.split()[0], "numpy": numpy.__version__, "scipy": scipy.__version__,
        "shapely": shapely.__version__, "geos": ".".join(map(str, shapely.geos_version)),
        "pillow": PIL.__version__, "fonttools": fontTools.version})
`

type PyCallable = ((arg?: string) => string) & { destroy?: () => void }

class FontFetchError extends Error {}

let pyodide: PyodideApi | null = null
let generate: PyCallable | null = null
let fatal = false
const fetchedFonts = new Map<string, string>()  // font URL -> path in the Pyodide file system

async function initialize(initialFontUrl: string) {
  const total = LOAD_STEP_COUNT
  const start = performance.now()
  post({ type: 'progress', step: 'runtime', index: 1, total, detail: `Pyodide ${PYODIDE_VERSION}` })
  const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE_INDEX_URL}pyodide.mjs`) as PyodideModule
  pyodide = await loadPyodide({ indexURL: PYODIDE_INDEX_URL })
  const runtimeMs = performance.now() - start

  post({ type: 'progress', step: 'package', index: 2, total, detail: PACKAGES.join(', ') })
  const packagesStart = performance.now()
  // loadPackage reports a failed download through errorCallback instead of throwing.
  const errors: string[] = []
  await pyodide.loadPackage(PACKAGES, { messageCallback: () => {}, errorCallback: message => errors.push(message) })
  if (errors.length > 0) throw new Error(`Packages could not be loaded: ${errors.join(' ').replace(/\s+/g, ' ').trim()}`)
  const packagesMs = { [PACKAGES.join(' + ')]: performance.now() - packagesStart }

  post({ type: 'progress', step: 'module', index: total, total, detail: '' })
  const t0 = performance.now()
  pyodide.FS.mkdirTree(MODULE_DIR)
  pyodide.FS.mkdirTree(FONT_DIR)
  pyodide.FS.writeFile(`${MODULE_DIR}/brutal_logo.py`, brutalLogoSource)
  pyodide.runPython(GLUE)
  generate = pyodide.globals.get('_dml_generate') as PyCallable
  await fontPath(initialFontUrl)
  const moduleMs = performance.now() - t0

  const versionsFn = pyodide.globals.get('_dml_versions') as PyCallable
  const versions = { pyodide: pyodide.version, ...JSON.parse(versionsFn()) as Record<string, string> }
  versionsFn.destroy?.()
  const timings: LoadTimings = { runtimeMs, packagesMs, moduleMs, totalMs: performance.now() - start }
  post({ type: 'ready', timings, versions })
}

async function fontPath(url: string): Promise<string> {
  const known = fetchedFonts.get(url)
  if (known !== undefined) return known
  const response = await fetch(url).catch((error: unknown) => {
    throw new FontFetchError(`Font request failed: ${String(error)} ${url}`)
  })
  if (!response.ok) throw new FontFetchError(`Font request failed: HTTP ${response.status} ${url}`)
  const path = `${FONT_DIR}/bundled-${fetchedFonts.size}`
  pyodide!.FS.writeFile(path, new Uint8Array(await response.arrayBuffer()))
  fetchedFonts.set(url, path)
  return path
}

// Python exceptions leave the runtime usable. Anything else (out of memory, a crashed WebAssembly
// call, a Pyodide fatal error) does not, and the page replaces the worker.
function isRecoverable(error: unknown): boolean {
  return error instanceof FontFetchError || (error instanceof Error && error.constructor.name === 'PythonError')
}

function message(error: unknown): string {
  if (!(error instanceof Error)) return String(error)
  const lines = error.message.trim().split('\n').filter(line => line.trim() !== '')
  // A Python traceback: the line naming the exception (the last one that looks like
  // "SomeError: ..."). Other errors lead with their summary.
  const line = error.constructor.name === 'PythonError'
    ? lines.findLast(l => /^[A-Za-z_][\w.]*(Error|Exception)\b/.test(l)) ?? lines[lines.length - 1]
    : lines[0]
  return (line ?? error.name).slice(0, 300)
}

async function runGenerate(id: number, params: GenerateParams) {
  const fontFile = params.font.kind === 'user' ? USER_FONT_PATH : await fontPath(params.font.url)
  const t0 = performance.now()
  const out = JSON.parse(generate!(JSON.stringify({
    text: params.text, font_path: fontFile, brutality: params.brutality, shape: params.shape, seed: params.seed,
    drip: params.drip, thick: params.thick, web: params.web, text_width: params.textWidth, fill: params.fill, height: params.height,
  }))) as { status: 'ok', svg: string, missing: string[], python_ms: number }
    | { status: 'no-glyphs', missing: string[] } | { status: 'bad-font', message: string }
  const workerMs = performance.now() - t0
  if (out.status === 'no-glyphs') post({ type: 'no-glyphs', id, missing: out.missing })
  else if (out.status === 'bad-font') post({ type: 'error', id, kind: 'font', message: out.message, fatal: false })
  else post({ type: 'result', id, svg: out.svg, missing: out.missing, pythonMs: out.python_ms, workerMs })
}

function resourceEntries(): ResourceEntry[] {
  return (performance.getEntriesByType('resource') as PerformanceResourceTiming[]).map(entry => ({
    name: entry.name,
    transferSize: entry.transferSize,
    encodedBodySize: entry.encodedBodySize,
    decodedBodySize: entry.decodedBodySize,
    duration: entry.duration,
  }))
}

// Messages are handled one at a time, in order. The page sends at most one generation at a time.
let queue = Promise.resolve()
scope.addEventListener('message', event => {
  const data = event.data
  queue = queue.then(() => handle(data))
})

async function handle(data: ToWorker) {
  if (data.type === 'resources') {
    post({ type: 'resources', id: data.id, entries: resourceEntries() })
    return
  }
  if (fatal) {
    post({ type: 'error', id: data.type === 'init' ? null : data.id, kind: 'init', message: 'The Python runtime has stopped.', fatal: true })
    return
  }
  try {
    if (data.type === 'init') await initialize(data.initialFontUrl)
    else if (data.type === 'set-user-font') {
      pyodide!.FS.writeFile(USER_FONT_PATH, new Uint8Array(data.bytes))
      post({ type: 'user-font-set', id: data.id })
    } else await runGenerate(data.id, data.params)
  } catch (error) {
    const recoverable = data.type === 'generate' && isRecoverable(error)
    fatal = !recoverable && data.type !== 'set-user-font'
    const kind = data.type === 'init' ? 'init'
      : data.type === 'set-user-font' || error instanceof FontFetchError ? 'font' : 'generate'
    post({ type: 'error', id: data.type === 'init' ? null : data.id, kind, message: message(error), fatal })
  }
}
