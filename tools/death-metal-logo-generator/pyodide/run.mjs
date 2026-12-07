// Run a Python script under the same Pyodide as the Death Metal Logo Generator page.
//
//   node tools/death-metal-logo-generator/pyodide/run.mjs <script.py> [args...]
//
// - The Pyodide version is read from src/features/death-metal-logo-generator/pyodideVersion.ts, so
//   this always matches the site. The runtime files and the wheels the site loads (numpy, scipy,
//   shapely, pillow, fonttools) are downloaded from the same jsDelivr URLs into
//   tools/death-metal-logo-generator/.pyodide-cache/<version>/ on first use. Wheels are checked
//   against the SHA-256 in pyodide-lock.json.
// - The repository is mounted at /repo, and the script runs with /repo as the current directory,
//   so paths relative to the repository root work and files written there appear on disk.
// - Behind an HTTP proxy, set NODE_USE_ENV_PROXY=1 so that Node's fetch uses HTTPS_PROXY.
//
// Pyodide is not an npm dependency of the project; this script only fetches the CDN files.
import { createHash } from 'node:crypto'
import { existsSync } from 'node:fs'
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const repoRoot = resolve(here, '..', '..', '..')
const PACKAGES = ['numpy', 'scipy', 'shapely', 'pillow', 'fonttools']
const CORE_FILES = ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']

async function pyodideVersion() {
  const source = await readFile(join(repoRoot, 'src', 'features', 'death-metal-logo-generator', 'pyodideVersion.ts'), 'utf8')
  const match = /PYODIDE_VERSION\s*=\s*'([^']+)'/.exec(source)
  if (match === null) throw new Error('PYODIDE_VERSION was not found in pyodideVersion.ts')
  return match[1]
}

async function download(url, path, sha256) {
  if (existsSync(path)) {
    if (sha256 === undefined) return
    const actual = createHash('sha256').update(await readFile(path)).digest('hex')
    if (actual === sha256) return
    console.error(`[pyodide] ${path} does not match its SHA-256; downloading it again.`)
  }
  console.error(`[pyodide] downloading ${url}`)
  let response
  try {
    response = await fetch(url)
  } catch (error) {
    const hint = process.env.HTTPS_PROXY && !process.env.NODE_USE_ENV_PROXY
      ? ' (HTTPS_PROXY is set: run with NODE_USE_ENV_PROXY=1 so that fetch uses it)' : ''
    throw new Error(`Download failed: ${url}${hint}`, { cause: error })
  }
  if (!response.ok) throw new Error(`Download failed: HTTP ${response.status} ${url}`)
  const bytes = Buffer.from(await response.arrayBuffer())
  if (sha256 !== undefined) {
    const actual = createHash('sha256').update(bytes).digest('hex')
    if (actual !== sha256) throw new Error(`SHA-256 mismatch for ${url}: expected ${sha256}, got ${actual}`)
  }
  await writeFile(path + '.part', bytes)
  await rename(path + '.part', path)
}

async function prepare(version) {
  const baseUrl = `https://cdn.jsdelivr.net/pyodide/v${version}/full/`
  const cacheDir = join(here, '..', '.pyodide-cache', version)
  await mkdir(cacheDir, { recursive: true })
  for (const file of CORE_FILES) await download(baseUrl + file, join(cacheDir, file))
  const lock = JSON.parse(await readFile(join(cacheDir, 'pyodide-lock.json'), 'utf8'))
  const needed = new Set()
  const visit = name => {
    if (needed.has(name)) return
    const entry = lock.packages[name]
    if (entry === undefined) throw new Error(`Package ${name} is not in pyodide-lock.json`)
    needed.add(name)
    entry.depends.forEach(visit)
  }
  PACKAGES.forEach(visit)
  for (const name of needed) {
    const entry = lock.packages[name]
    await download(baseUrl + entry.file_name, join(cacheDir, entry.file_name), entry.sha256)
  }
  return cacheDir
}

async function main() {
  const [script, ...args] = process.argv.slice(2)
  if (script === undefined) {
    console.error('usage: node tools/death-metal-logo-generator/pyodide/run.mjs <script.py> [args...]')
    process.exit(2)
  }
  const scriptPath = resolve(script)
  const fromRoot = relative(repoRoot, scriptPath)
  if (fromRoot.startsWith('..')) throw new Error('The script must be inside the repository.')
  const pyScript = '/repo/' + fromRoot.split(sep).join('/')

  const version = await pyodideVersion()
  const cacheDir = await prepare(version)
  const { loadPyodide } = await import(pathToFileURL(join(cacheDir, 'pyodide.mjs')).href)
  const pyodide = await loadPyodide({
    indexURL: cacheDir + sep,
    stdout: line => process.stdout.write(line + '\n'),
    stderr: line => process.stderr.write(line + '\n'),
  })
  await pyodide.loadPackage(PACKAGES, { messageCallback: () => {} })
  pyodide.FS.mkdirTree('/repo')
  pyodide.FS.mount(pyodide.FS.filesystems.NODEFS, { root: repoRoot }, '/repo')
  pyodide.globals.set('_run_argv', pyodide.toPy([pyScript, ...args]))
  const code = pyodide.runPython(`
import os, runpy, sys
sys.argv = list(_run_argv)
sys.path.insert(0, os.path.dirname(sys.argv[0]))  # as \`python script.py\` does
os.chdir('/repo')
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
    _code = 0
except SystemExit as e:
    _code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
_code
`)
  process.exitCode = code
}

main().catch(error => {
  console.error(error)
  process.exit(1)
})
