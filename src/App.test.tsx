// @vitest-environment jsdom
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it } from 'vitest'
import App, { REPOSITORY_URL } from './App'
import { LanguageProvider } from './shared/i18n/LanguageProvider'
import { appI18n } from './shared/i18n/i18n'

async function render(locale: 'en' | 'ja') {
  await appI18n.changeLanguage(locale)
  const host = document.createElement('div')
  host.innerHTML = renderToStaticMarkup(<LanguageProvider initialLocale={locale}><App /></LanguageProvider>)
  return host
}

afterEach(async () => { await appI18n.changeLanguage('en') })

describe('application shell', () => {
  it.each([
    ['en', 'Alpha', 'This is an alpha version.'],
    ['ja', 'α版', 'アルファ版です。'],
  ] as const)('marks the %s page as an alpha version', async (locale, badge, notice) => {
    const host = await render(locale)
    expect(host.querySelector('main h1 .site-badge')?.textContent).toBe(badge)
    expect(host.querySelector('main .site-page-notice')?.textContent).toContain(notice)
  })

  it('links to the repository and offers the language select in the navigation', async () => {
    const host = await render('en')
    expect(host.querySelector(`.site-nav a[href="${REPOSITORY_URL}"]`)?.getAttribute('target')).toBe('_blank')
    expect(host.querySelector('.site-nav .app-language-select select')).not.toBeNull()
  })
})
