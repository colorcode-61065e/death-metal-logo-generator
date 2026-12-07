export const LANGUAGE_STORAGE_KEY = 'indivijewel.display.language'
export const APP_LOCALES = ['ja', 'en'] as const
export type AppLocale = (typeof APP_LOCALES)[number]

type PreferenceStorage = Pick<Storage, 'getItem' | 'setItem'>
export type StorageAccess = () => PreferenceStorage
export interface BrowserLanguages { readonly languages?: readonly string[]; readonly language?: string }

const browserStorage: StorageAccess = () => window.localStorage
const browserLanguages = (): BrowserLanguages => typeof navigator === 'undefined' ? {} : navigator

export function normalizeLocale(value: unknown): AppLocale | undefined {
  if (typeof value !== 'string') return undefined
  const base = value.trim().toLowerCase().split(/[-_]/, 1)[0]
  return base === 'ja' || base === 'en' ? base : undefined
}

export function resolveBrowserLocale(browser: BrowserLanguages = browserLanguages()): AppLocale {
  let preferred: readonly string[] = []
  try { if (Array.isArray(browser.languages) && browser.languages.length > 0) preferred = browser.languages }
  catch { /* Try the single-language API below. */ }
  if (preferred.length === 0) {
    try { if (browser.language) preferred = [browser.language] }
    catch { /* No browser language API is usable. */ }
  }
  for (const value of preferred) {
    const locale = normalizeLocale(value)
    if (locale) return locale
  }
  return 'en'
}

export function readLanguagePreference(storage: StorageAccess = browserStorage,
  browser: BrowserLanguages = browserLanguages()): AppLocale {
  try {
    const stored = storage().getItem(LANGUAGE_STORAGE_KEY)
    if (stored === 'ja' || stored === 'en') return stored
  } catch { /* Browser preference remains available when storage access is denied. */ }
  return resolveBrowserLocale(browser)
}

export function writeLanguagePreference(locale: AppLocale, storage: StorageAccess = browserStorage): boolean {
  try { storage().setItem(LANGUAGE_STORAGE_KEY, locale); return true }
  catch { return false }
}
