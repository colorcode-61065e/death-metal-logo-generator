import i18next, { createInstance, type i18n } from 'i18next'
import { initReactI18next } from 'react-i18next'
import { resources } from './resources'
import type { AppLocale } from './languagePreference'

const options = (language: AppLocale) => ({
  resources,
  lng: language,
  fallbackLng: 'en',
  supportedLngs: ['en', 'ja'],
  defaultNS: 'translation',
  interpolation: { escapeValue: false },
  returnNull: false,
  initImmediate: false,
} as const)

export function createAppI18n(language: AppLocale): i18n {
  const instance = createInstance()
  void instance.use(initReactI18next).init(options(language))
  return instance
}

// Components rendered in isolation by tests still use the same bundled English baseline.
if (!i18next.isInitialized) void i18next.use(initReactI18next).init(options('en'))
export const appI18n = i18next
