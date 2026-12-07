import { useTranslation } from 'react-i18next'
import './app/siteNav.css'
import { DeathMetalLogoGeneratorPage } from './features/death-metal-logo-generator/DeathMetalLogoGeneratorPage'
import { LanguageSelect } from './shared/i18n/LanguageSelect'

export const REPOSITORY_URL = 'https://github.com/colorcode-61065e/death-metal-logo-generator'

export function App() {
  const { t } = useTranslation()
  return <>
    <header className="site-nav">
      <nav className="site-nav-inner" aria-label={t('app.nav.label')}>
        <a className="site-nav-brand" href="/" aria-current="page">{t('deathMetalLogo.title')}</a>
        <div className="site-nav-trailing">
          <a className="site-nav-external" href={REPOSITORY_URL} target="_blank" rel="noopener noreferrer">{t('app.nav.repository')}</a>
          <LanguageSelect />
        </div>
      </nav>
    </header>
    <DeathMetalLogoGeneratorPage />
  </>
}

export default App
