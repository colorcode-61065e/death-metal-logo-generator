import { describe, expect, it } from 'vitest'
import { layoutForText, limitText, MAX_CHARS_PER_LINE, textForGeneration } from './layoutPreset'
import { checkUserFontBytes, checkUserFontName } from './userFont'

describe('text placement', () => {
  it('uses the reference values for one and three lines and the midpoint for two', () => {
    expect(layoutForText('indiviJewel')).toEqual({ textWidth: 0.68, fill: 0.42, height: 640 })
    expect(layoutForText('A\nB')).toEqual({ textWidth: 0.65, fill: 0.52, height: 730 })
    expect(layoutForText('INDIVI\nJEWEL\nKEYS')).toEqual({ textWidth: 0.62, fill: 0.62, height: 820 })
  })

  it('does not count blank lines', () => {
    expect(layoutForText('A\n\n  \n')).toEqual(layoutForText('A'))
    expect(textForGeneration('  A \n\n B\r\n')).toBe('A\nB')
  })
})

describe('input limits', () => {
  it('keeps at most three lines of at most twenty characters', () => {
    expect(limitText('1\n2\n3\n4')).toBe('1\n2\n3')
    expect(limitText('x'.repeat(30))).toBe('x'.repeat(MAX_CHARS_PER_LINE))
  })

  it('counts characters as code points', () => {
    const emoji = '😈'.repeat(25)
    expect(Array.from(limitText(emoji))).toHaveLength(MAX_CHARS_PER_LINE)
  })
})

describe('user font checks', () => {
  it('accepts .ttf and .otf only', () => {
    expect(checkUserFontName('Brutal.TTF')).toBeNull()
    expect(checkUserFontName('brutal.otf')).toBeNull()
    expect(checkUserFontName('brutal.woff2')).toBe('extension')
  })

  it('accepts TrueType and CFF outlines, and rejects collections and web fonts', () => {
    const file = (tag: number[]) => new Uint8Array([...tag, 0, 0, 0, 0, 0, 0, 0, 0]).buffer
    expect(checkUserFontBytes(file([0, 1, 0, 0]))).toBeNull()
    expect(checkUserFontBytes(file([0x4f, 0x54, 0x54, 0x4f]))).toBeNull()  // OTTO
    expect(checkUserFontBytes(file([0x74, 0x74, 0x63, 0x66]))).toBe('format')  // ttcf
    expect(checkUserFontBytes(file([0x77, 0x4f, 0x46, 0x32]))).toBe('format')  // wOF2
  })
})
