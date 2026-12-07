import { createContext, useContext, useEffect, useState } from 'react'
import type { AppLocale } from './languagePreference'

export type LanguageGuard = () => boolean
export interface LanguageContextValue {
  readonly locale: AppLocale
  readonly blocked: boolean
  readonly request: (locale: AppLocale) => boolean
  readonly registerGuard: (token: object, blocked: boolean, guard: LanguageGuard) => void
  readonly unregisterGuard: (token: object) => void
}

export const fallbackLanguageContext: LanguageContextValue = {
  locale: 'en', blocked: false, request: () => false, registerGuard: () => undefined, unregisterGuard: () => undefined,
}
export const LanguageContext = createContext<LanguageContextValue>(fallbackLanguageContext)

export function useAppLanguage() {
  return useContext(LanguageContext)
}

export function useLanguageGuard(blocked: boolean, guard: LanguageGuard) {
  const { registerGuard, unregisterGuard } = useAppLanguage()
  const [token] = useState<object>(() => ({}))
  useEffect(() => {
    registerGuard(token, blocked, guard)
    return () => unregisterGuard(token)
  }, [blocked, guard, registerGuard, token, unregisterGuard])
}
