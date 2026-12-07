/// <reference types="node" />
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { findBundledFont } from './bundledFonts'
import { DEFAULT_SETTINGS } from './defaultSettings'
import { layoutForText, limitText, textForGeneration } from './layoutPreset'
import { PYODIDE_VERSION } from './pyodideVersion'

const sampleFile = (name: string) => new URL(`./sample/${name}`, import.meta.url)
const info = JSON.parse(readFileSync(sampleFile('sample-logo.json'), 'utf8')) as {
  settings: unknown, layout: unknown, sha256: string, pyodide: string,
}

// When one of these fails, make the sample again:
//   node tools/death-metal-logo-generator/pyodide/run.mjs tools/death-metal-logo-generator/make_sample_logo.py
describe('sample logo', () => {
  it('was made from the current default settings', () => {
    expect(info.settings).toEqual(DEFAULT_SETTINGS)
    expect(info.layout).toEqual(layoutForText(textForGeneration(DEFAULT_SETTINGS.text)))
  })

  it('was made with the Pyodide version the page loads', () => {
    expect(info.pyodide).toBe(PYODIDE_VERSION)
  })

  it('is the SVG recorded next to it', () => {
    const svg = readFileSync(sampleFile('sample-logo.svg'))
    expect(createHash('sha256').update(svg).digest('hex')).toBe(info.sha256)
    expect(svg.toString('utf8').startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true)
  })

  it('matches what the page sends for the default input', () => {
    expect(findBundledFont(DEFAULT_SETTINGS.fontId)).toBeDefined()
    expect(limitText(DEFAULT_SETTINGS.text)).toBe(DEFAULT_SETTINGS.text)
    expect(textForGeneration(DEFAULT_SETTINGS.text)).toBe(DEFAULT_SETTINGS.text)
  })
})
