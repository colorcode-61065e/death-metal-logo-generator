/**
 * The page's initial settings. They live in defaultSettings.json so that the tool that makes the
 * sample logo (tools/death-metal-logo-generator/make_sample_logo.py) reads the same values.
 * After changing them, make the sample logo again (see that tool).
 */
import settings from './defaultSettings.json'
import { LOGO_SHAPES, type LogoShape } from './protocol'

export interface DefaultSettings {
  readonly text: string
  readonly fontId: string
  readonly brutality: number
  readonly shape: LogoShape
  readonly drip: number
  readonly thick: boolean
  readonly web: number
  readonly seed: number
}

function checkShape(value: string): LogoShape {
  if (!(LOGO_SHAPES as readonly string[]).includes(value)) throw new Error(`Unknown logo shape in defaultSettings.json: ${value}`)
  return value as LogoShape
}

export const DEFAULT_SETTINGS: DefaultSettings = { ...settings, shape: checkShape(settings.shape) }
