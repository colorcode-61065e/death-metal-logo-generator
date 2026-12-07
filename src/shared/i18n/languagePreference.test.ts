import { describe, expect, it, vi } from 'vitest'
import { LANGUAGE_STORAGE_KEY, readLanguagePreference, resolveBrowserLocale, writeLanguagePreference } from './languagePreference'

const storage = (value: string | null, setItem = vi.fn()) => () => ({ getItem: vi.fn(() => value), setItem })

describe('App language preference resolution and persistence', () => {
  it.each([['ja', 'ja'], ['en', 'en']] as const)('uses valid stored %s before browser preferences', (stored, expected) => {
    expect(readLanguagePreference(storage(stored), { languages: [stored === 'ja' ? 'en-US' : 'ja-JP'] })).toBe(expected)
  })
  it.each([
    [{ languages: ['ja-JP'] }, 'ja'], [{ languages: ['en-GB'] }, 'en'],
    [{ languages: ['fr-FR', 'en-US', 'ja'] }, 'en'], [{ languages: ['fr-FR', 'ja-JP'] }, 'ja'],
    [{ languages: ['fr-FR', 'de-DE'], language: 'ja-JP' }, 'en'],
    [{ languages: ['fr-FR'] }, 'en'], [{ languages: [], language: 'ja-JP' }, 'ja'],
    [{}, 'en'],
  ] as const)('resolves browser languages in priority order %#', (browser, expected) => {
    expect(resolveBrowserLocale(browser)).toBe(expected)
    const setItem = vi.fn()
    expect(readLanguagePreference(storage(null, setItem), browser)).toBe(expected)
    expect(setItem).not.toHaveBeenCalled()
  })
  it.each(['', 'fr', 'bogus', 'JA', '{"locale":"ja"}'])('ignores invalid stored value %s', value => {
    expect(readLanguagePreference(storage(value), { languages: ['ja-JP'] })).toBe('ja')
  })
  it('falls back from storage read errors and preserves the independent Legend Font key on write', () => {
    expect(readLanguagePreference(() => { throw Error('SecurityError') }, { languages: ['ja'] })).toBe('ja')
    const values = new Map([['indivijewel.display.legendFontPreset', 'pixel']])
    const local = () => ({ getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value) } })
    expect(writeLanguagePreference('ja', local)).toBe(true)
    expect(values.get(LANGUAGE_STORAGE_KEY)).toBe('ja')
    expect(values.get('indivijewel.display.legendFontPreset')).toBe('pixel')
  })
  it('reports write failure without throwing', () => {
    expect(writeLanguagePreference('ja', () => ({ getItem: () => null, setItem: () => { throw Error('QuotaExceededError') } }))).toBe(false)
  })
  it('survives browser language getters that are unavailable', () => {
    const browser = Object.defineProperties({}, {
      languages: { get: () => { throw Error('unavailable') } },
      language: { get: () => { throw Error('unavailable') } },
    })
    expect(resolveBrowserLocale(browser)).toBe('en')
  })
})
