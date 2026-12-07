import { app as enApp } from './resources/en/app'
import { deathMetalLogo as enDeathMetalLogo } from './resources/en/deathMetalLogo'
import { app as jaApp } from './resources/ja/app'
import { deathMetalLogo as jaDeathMetalLogo } from './resources/ja/deathMetalLogo'

// One file per responsibility and locale; keys and the single namespace are unchanged.
export const en = { ...enApp, ...enDeathMetalLogo } as const
export const ja = { ...jaApp, ...jaDeathMetalLogo } as const

export const resources = { en: { translation: en }, ja: { translation: ja } } as const
