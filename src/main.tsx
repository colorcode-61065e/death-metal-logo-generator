import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { LanguageProvider } from './shared/i18n/LanguageProvider'
import { appI18n } from './shared/i18n/i18n'
import { readLanguagePreference } from './shared/i18n/languagePreference'

const initialLocale = readLanguagePreference()
void appI18n.changeLanguage(initialLocale)
document.documentElement.lang = initialLocale

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LanguageProvider initialLocale={initialLocale}><App /></LanguageProvider>
  </StrictMode>,
)
