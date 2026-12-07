import { describe, expect, it } from 'vitest'
import { createAppI18n } from './i18n'
import { en, ja } from './resources'
import { inspectResourceContract } from './resourceContract'

describe('bundled translation resources', () => {
  it('has every semantic message and matching interpolation variables in Japanese', () => {
    expect(inspectResourceContract(en, { ja })).toEqual([])
  })
  it('falls back to the English baseline for an unsupported locale', () => {
    const i18n = createAppI18n('en')
    expect(i18n.t('deathMetalLogo.title', { lng: 'fr' })).toBe(i18n.t('deathMetalLogo.title'))
  })
})
