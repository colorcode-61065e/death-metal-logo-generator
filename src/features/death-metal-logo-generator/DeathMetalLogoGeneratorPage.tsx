import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { PageFrame } from '../../app/PageFrame'
import { BenchPanel } from './BenchPanel'
import { BUNDLED_FONTS, bundledFontLicenseUrl, bundledFontUrl, findBundledFont } from './bundledFonts'
import { CommitSlider } from './CommitSlider'
import { DEFAULT_SETTINGS } from './defaultSettings'
import { layoutForText, limitText, MAX_CHARS_PER_LINE, MAX_LINES, textForGeneration } from './layoutPreset'
import { LogoGenerator, type GenerationOutcome, type GeneratorState } from './logoGenerator'
import { PYODIDE_VERSION } from './pyodideVersion'
import { LOAD_STEP_COUNT, LOGO_SHAPES, type GenerateParams, type LogoShape } from './protocol'
import { SAMPLE_LOGO_URL } from './sampleLogo'
import { downloadBlob, PNG_WIDTH, svgToPngBlob } from './svgExport'
import { checkUserFontBytes, checkUserFontName, type UserFontProblem } from './userFont'
import './deathMetalLogoGenerator.css'

const USER_FONT = 'user'
const MAX_SEED = 2 ** 31 - 1

const randomSeed = () => Math.floor(Math.random() * 100_000)

function createWorker() {
  return new Worker(new URL('./logoWorker.ts', import.meta.url), { type: 'module', name: 'death-metal-logo-generator' })
}

type Notice =
  | { readonly kind: 'missing', readonly chars: readonly string[] }
  | { readonly kind: 'noGlyphs' }
  | { readonly kind: 'generateError' | 'fontError' | 'pngError', readonly message: string }

const SOFTWARE: readonly (readonly [string, string, string])[] = [
  ['Pyodide', 'MPL-2.0', 'https://github.com/pyodide/pyodide'],
  ['CPython', 'PSF License', 'https://www.python.org/'],
  ['NumPy', 'BSD-3-Clause', 'https://numpy.org/'],
  ['SciPy', 'BSD-3-Clause', 'https://scipy.org/'],
  ['Shapely', 'BSD-3-Clause', 'https://github.com/shapely/shapely'],
  ['GEOS', 'LGPL-2.1', 'https://libgeos.org/'],
  ['fontTools', 'MIT', 'https://github.com/fonttools/fonttools'],
  ['Pillow', 'MIT-CMU', 'https://python-pillow.github.io/'],
]

export function DeathMetalLogoGeneratorPage() {
  const { t } = useTranslation()
  const [text, setText] = useState(DEFAULT_SETTINGS.text)
  const [fontId, setFontId] = useState(DEFAULT_SETTINGS.fontId)
  const [userFontName, setUserFontName] = useState<string | null>(null)
  const [userFontProblem, setUserFontProblem] = useState<UserFontProblem | null>(null)
  const [brutality, setBrutality] = useState(DEFAULT_SETTINGS.brutality)
  const [shape, setShape] = useState<LogoShape>(DEFAULT_SETTINGS.shape)
  const [drip, setDrip] = useState(DEFAULT_SETTINGS.drip)
  const [thick, setThick] = useState(DEFAULT_SETTINGS.thick)
  const [web, setWeb] = useState(DEFAULT_SETTINGS.web)
  const [seed, setSeed] = useState(DEFAULT_SETTINGS.seed)
  const [state, setState] = useState<GeneratorState>({ status: 'loading', step: 'runtime', index: 1, total: LOAD_STEP_COUNT, detail: '' })
  const [readyCount, setReadyCount] = useState(0)
  const [svg, setSvg] = useState<string | null>(null)
  // Until the first generation answers, the preview shows the sample logo (made beforehand).
  const [firstAnswered, setFirstAnswered] = useState(false)
  // Generate without the 300 ms wait for the next request: after a slider is released, and for the
  // first request after the worker becomes ready (typing still waits).
  const immediate = useRef(false)
  const scheduledAtReady = useRef(0)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [benchRunning, setBenchRunning] = useState(false)
  // Created once; the worker itself starts in the effect below (and again after StrictMode's remount).
  const [generator] = useState(() => new LogoGenerator(createWorker, {
    initialFontUrl: bundledFontUrl(findBundledFont(DEFAULT_SETTINGS.fontId)!),
    onState: setState,
    onReady: () => setReadyCount(count => count + 1),
  }))
  const fontInput = useRef<HTMLInputElement>(null)
  const benchRepeat = useMemo(() => {
    const value = new URLSearchParams(window.location.search).get('bench')
    return value === null ? null : Math.min(10, Math.max(1, Number(value) || 3))
  }, [])

  useEffect(() => {
    generator.start()
    return () => generator.dispose()
  }, [generator])

  const generationText = textForGeneration(text)
  const params = useMemo<GenerateParams | null>(() => {
    if (generationText === '') return null
    const bundled = findBundledFont(fontId)
    if (bundled === undefined && userFontName === null) return null
    return {
      text: generationText,
      font: bundled !== undefined ? { kind: 'bundled', id: bundled.id, url: bundledFontUrl(bundled) } : { kind: 'user' },
      brutality, shape, seed, drip, thick, web, ...layoutForText(generationText),
    }
  }, [generationText, fontId, userFontName, brutality, shape, seed, drip, thick, web])

  useEffect(() => {
    if (params === null || benchRunning || readyCount === 0) return
    const delayMs = immediate.current || scheduledAtReady.current !== readyCount ? 0 : undefined
    immediate.current = false
    scheduledAtReady.current = readyCount
    generator.schedule(params, (outcome: GenerationOutcome) => {
      if (outcome.kind !== 'crashed') setFirstAnswered(true)
      if (outcome.kind === 'done') {
        setSvg(outcome.svg)
        setNotice(outcome.missing.length > 0 ? { kind: 'missing', chars: outcome.missing } : null)
      } else if (outcome.kind === 'no-glyphs') {
        setSvg(null)
        setNotice({ kind: 'noGlyphs' })
      } else if (outcome.kind === 'error') {
        setNotice({ kind: outcome.errorKind === 'font' ? 'fontError' : 'generateError', message: outcome.message })
      }
    }, delayMs)
    return () => generator.cancelSchedule()
  }, [generator, params, benchRunning, readyCount])

  const onFontFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file === undefined) return
    const problem = checkUserFontName(file.name) ?? checkUserFontBytes(await file.arrayBuffer())
    setUserFontProblem(problem)
    if (problem !== null) return
    const result = await generator.setUserFont(await file.arrayBuffer())
    if (!result.ok) { setNotice({ kind: 'fontError', message: result.message }); return }
    setUserFontName(file.name)
    setFontId(USER_FONT)
  }

  const downloadName = `death-metal-logo-${seed}`
  const downloadPng = async () => {
    if (svg === null) return
    try {
      downloadBlob(await svgToPngBlob(svg), `${downloadName}.png`)
    } catch (error) {
      setNotice({ kind: 'pngError', message: error instanceof Error ? error.message : String(error) })
    }
  }

  const commitSlider = (set: (value: number) => void) => (value: number) => {
    immediate.current = true
    set(value)
  }

  const loading = state.status === 'loading'
  // The sample stands in while loading, and after that until the first result arrives (only when
  // there is something to generate). It is never offered for download: svg stays null.
  const showSample = svg === null && !firstAnswered && state.status !== 'crashed' && (loading || params !== null)
  const title = <>{t('deathMetalLogo.title')}<span className="site-badge">{t('deathMetalLogo.alpha.badge')}</span></>
  return <PageFrame className="dml-page" title={title} lead={t('deathMetalLogo.lead')} notice={t('deathMetalLogo.alpha.notice')}>
    <div className="dml-layout">
      <section className="dml-controls" aria-label={t('deathMetalLogo.controls')}>
        <label className="dml-field">
          <span className="dml-label">{t('deathMetalLogo.text.label')}</span>
          <textarea rows={MAX_LINES} value={text} onChange={event => setText(limitText(event.target.value))}
            spellCheck={false} disabled={benchRunning} />
          <span className="dml-hint">{t('deathMetalLogo.text.hint', { lines: MAX_LINES, chars: MAX_CHARS_PER_LINE })}</span>
        </label>

        <fieldset className="dml-field" disabled={benchRunning}>
          <legend className="dml-label">{t('deathMetalLogo.font.label')}</legend>
          <select value={fontId} onChange={event => setFontId(event.target.value)} aria-label={t('deathMetalLogo.font.label')}>
            {BUNDLED_FONTS.map(font => <option key={font.id} value={font.id}>{font.name}</option>)}
            <option value={USER_FONT}>{t('deathMetalLogo.font.user')}</option>
          </select>
          {fontId === USER_FONT && <div className="dml-user-font">
            <button type="button" onClick={() => fontInput.current?.click()}>{t('deathMetalLogo.font.choose')}</button>
            <input ref={fontInput} type="file" accept=".ttf,.otf" hidden onChange={event => void onFontFile(event)} />
            <span className="dml-hint">{userFontName !== null
              ? t('deathMetalLogo.font.current', { name: userFontName }) : t('deathMetalLogo.font.none')}</span>
            {userFontProblem !== null && <span className="dml-error" role="alert">{t(`deathMetalLogo.font.${userFontProblem}`)}</span>}
            <span className="dml-hint">{t('deathMetalLogo.font.privacy')}</span>
          </div>}
        </fieldset>

        <CommitSlider label={t('deathMetalLogo.brutality')} value={brutality} onCommit={commitSlider(setBrutality)} disabled={benchRunning} />

        <label className="dml-field">
          <span className="dml-label">{t('deathMetalLogo.shape.label')}</span>
          <select value={shape} onChange={event => setShape(event.target.value as LogoShape)} disabled={benchRunning}>
            {LOGO_SHAPES.map(value => <option key={value} value={value}>{t(`deathMetalLogo.shape.${value}`)}</option>)}
          </select>
        </label>

        <CommitSlider label={t('deathMetalLogo.drip')} value={drip} onCommit={commitSlider(setDrip)} disabled={benchRunning} />

        <CommitSlider label={t('deathMetalLogo.web')} value={web} onCommit={commitSlider(setWeb)} disabled={benchRunning} />

        <label className="dml-check">
          <input type="checkbox" checked={thick} onChange={event => setThick(event.target.checked)} disabled={benchRunning} />
          <span className="dml-label">{t('deathMetalLogo.thick')}</span>
        </label>

        <div className="dml-field">
          <label className="dml-label" htmlFor="dml-seed">{t('deathMetalLogo.seed.label')}</label>
          <div className="dml-row">
            <input id="dml-seed" type="number" min={0} max={MAX_SEED} step={1} value={seed} disabled={benchRunning}
              onChange={event => {
                const value = Math.trunc(Number(event.target.value))
                if (Number.isFinite(value)) setSeed(Math.min(MAX_SEED, Math.max(0, value)))
              }} />
            <button type="button" onClick={() => setSeed(randomSeed())} disabled={benchRunning}>{t('deathMetalLogo.seed.random')}</button>
          </div>
        </div>
      </section>

      <section className="dml-output" aria-live="polite">
        {!showSample && <StatusLine state={state} onRestart={() => generator.restart()} />}
        {generationText === '' && <p className="dml-warning">{t('deathMetalLogo.text.empty')}</p>}
        {notice !== null && <p className={notice.kind === 'missing' ? 'dml-warning' : 'dml-error'} role="alert">
          {notice.kind === 'missing' ? t('deathMetalLogo.result.missing', { chars: notice.chars.join(' ') })
            : notice.kind === 'noGlyphs' ? t('deathMetalLogo.result.noGlyphs')
              : notice.kind === 'pngError' ? t('deathMetalLogo.download.pngError', { message: notice.message })
                : t(`deathMetalLogo.result.${notice.kind}`, { message: notice.message })}
        </p>}
        <div className={'dml-preview' + (state.status === 'generating' ? ' dml-preview-busy' : '')}>
          {svg !== null
            ? <img src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`} alt={t('deathMetalLogo.result.preview')} />
            : showSample
              ? <>
                <img className="dml-sample" src={SAMPLE_LOGO_URL} alt={t('deathMetalLogo.result.sampleAlt')} />
                <span className="dml-sample-badge">{t('deathMetalLogo.result.sampleBadge')}</span>
                <div className="dml-sample-overlay">
                  <StatusLine state={state} onRestart={() => generator.restart()} />
                  <span className="dml-sample-note">{loading ? t('deathMetalLogo.status.firstLoad') : t('deathMetalLogo.result.sampleNote')}</span>
                </div>
              </>
              : <span className="dml-placeholder">{loading ? t('deathMetalLogo.status.firstLoad') : t('deathMetalLogo.result.placeholder')}</span>}
        </div>
        <div className="dml-row">
          <button type="button" disabled={svg === null}
            onClick={() => svg !== null && downloadBlob(new Blob([svg], { type: 'image/svg+xml' }), `${downloadName}.svg`)}>
            {t('deathMetalLogo.download.svg')}</button>
          <button type="button" disabled={svg === null} onClick={() => void downloadPng()}>
            {t('deathMetalLogo.download.png', { width: PNG_WIDTH })}</button>
        </div>
        {benchRepeat !== null && <BenchPanel generator={generator} repeat={benchRepeat}
          ready={readyCount > 0 && state.status !== 'crashed'} running={benchRunning} onRunningChange={setBenchRunning} />}
      </section>
    </div>

    <section className="site-section dml-credits">
      <h2>{t('deathMetalLogo.credits.title')}</h2>
      <h3>{t('deathMetalLogo.credits.fonts')}</h3>
      <ul>
        {BUNDLED_FONTS.map(font => <li key={font.id}>
          {font.name} — {font.copyright}. <a href={bundledFontLicenseUrl(font)}>{t('deathMetalLogo.credits.license')} (OFL.txt)</a>
        </li>)}
      </ul>
      <h3>{t('deathMetalLogo.credits.software')}</h3>
      <ul>
        {SOFTWARE.map(([name, license, href]) => <li key={name}>
          <a href={href} target="_blank" rel="noopener noreferrer">{name}</a>{name === 'Pyodide' ? ` ${PYODIDE_VERSION}` : ''} — {license}
        </li>)}
      </ul>
      <p>{t('deathMetalLogo.credits.cdn')}</p>
      <p>{t('deathMetalLogo.credits.skeleton')}</p>
    </section>
  </PageFrame>
}

function StatusLine({ state, onRestart }: { state: GeneratorState, onRestart: () => void }) {
  const { t } = useTranslation()
  if (state.status === 'ready') return null
  if (state.status === 'generating') return <p className="dml-status">{t('deathMetalLogo.status.generating')}</p>
  if (state.status === 'crashed') return <div className="dml-error dml-row" role="alert">
    <span>{t('deathMetalLogo.status.crashed', { message: state.message })}</span>
    <button type="button" onClick={onRestart}>{t('deathMetalLogo.status.restart')}</button>
  </div>
  const label = state.step === 'runtime' ? t('deathMetalLogo.status.runtime')
    : state.step === 'package' ? t('deathMetalLogo.status.package') : t('deathMetalLogo.status.module')
  return <div className="dml-status">
    <span>{label}({t('deathMetalLogo.status.step', { index: state.index, total: state.total })})</span>
    <progress value={state.index - 1} max={state.total} />
  </div>
}
