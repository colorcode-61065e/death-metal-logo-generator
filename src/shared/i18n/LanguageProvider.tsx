import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { I18nextProvider } from 'react-i18next'
import { appI18n } from './i18n'
import { readLanguagePreference, writeLanguagePreference } from './languagePreference'
import type { AppLocale } from './languagePreference'
import { LanguageContext } from './languageContext'
import type { LanguageGuard } from './languageContext'

export function LanguageProvider({ children, initialLocale }: { children: React.ReactNode; initialLocale?: AppLocale }) {
  const [locale, setLocale] = useState<AppLocale>(() => initialLocale ?? readLanguagePreference())
  const guards = useRef(new Map<object, { blocked: boolean; guard: LanguageGuard }>())
  const [blocked, setBlocked] = useState(false)
  const refreshBlocked = useCallback(() => setBlocked([...guards.current.values()].some(item => item.blocked)), [])
  const registerGuard = useCallback((token: object, value: boolean, guard: LanguageGuard) => {
    guards.current.set(token, { blocked: value, guard })
    refreshBlocked()
  }, [refreshBlocked])
  const unregisterGuard = useCallback((token: object) => {
    guards.current.delete(token)
    refreshBlocked()
  }, [refreshBlocked])
  const request = useCallback((next: AppLocale) => {
    if ([...guards.current.values()].some(item => item.guard())) return false
    setLocale(next)
    writeLanguagePreference(next)
    return true
  }, [])
  useEffect(() => {
    void appI18n.changeLanguage(locale)
    document.documentElement.lang = locale
  }, [locale])
  const value = useMemo(() => ({ locale, blocked, request, registerGuard, unregisterGuard }),
    [locale, blocked, request, registerGuard, unregisterGuard])
  return <I18nextProvider i18n={appI18n}><LanguageContext.Provider value={value}>{children}</LanguageContext.Provider></I18nextProvider>
}
