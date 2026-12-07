/**
 * The sample logo shown in the preview while Python is loading. It is made beforehand from the
 * default settings with the same Pyodide as the page (tools/death-metal-logo-generator/
 * make_sample_logo.py), so the first real result for the default input is the same SVG.
 */
import sampleLogoUrl from './sample/sample-logo.svg?url'

export const SAMPLE_LOGO_URL: string = sampleLogoUrl
