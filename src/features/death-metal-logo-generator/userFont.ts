/**
 * Checks on a font file the user brings from their own device. The file is only read in the
 * browser and handed to the Web Worker; it is never uploaded.
 */

export const MAX_USER_FONT_BYTES = 30 * 1024 * 1024

export type UserFontProblem = 'extension' | 'format' | 'size'

const ACCEPTED_EXTENSIONS = ['.ttf', '.otf']

// sfnt version tags: TrueType outlines (0x00010000 or 'true') and CFF outlines ('OTTO').
// Collections ('ttcf'), WOFF and WOFF2 are not accepted.
const SFNT_TAGS = [0x00010000, 0x74727565, 0x4f54544f]

export function checkUserFontName(name: string): UserFontProblem | null {
  const lower = name.toLowerCase()
  return ACCEPTED_EXTENSIONS.some(ext => lower.endsWith(ext)) ? null : 'extension'
}

export function checkUserFontBytes(bytes: ArrayBuffer): UserFontProblem | null {
  if (bytes.byteLength > MAX_USER_FONT_BYTES) return 'size'
  if (bytes.byteLength < 12) return 'format'
  const tag = new DataView(bytes).getUint32(0)
  return SFNT_TAGS.includes(tag) ? null : 'format'
}
