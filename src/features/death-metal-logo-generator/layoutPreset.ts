/** Input limits and the text placement chosen from the number of lines. */

export const MAX_LINES = 3
export const MAX_CHARS_PER_LINE = 20

export interface LogoLayout {
  readonly textWidth: number
  readonly fill: number
  readonly height: number
}

// One and three lines are the reference values; two lines sit halfway between them.
const LAYOUTS: Readonly<Record<1 | 2 | 3, LogoLayout>> = {
  1: { textWidth: 0.68, fill: 0.42, height: 640 },
  2: { textWidth: 0.65, fill: 0.52, height: 730 },
  3: { textWidth: 0.62, fill: 0.62, height: 820 },
}

export function splitLines(text: string): string[] {
  return text.replace(/\r\n?/g, '\n').split('\n')
}

/** Lines that hold something other than whitespace. Blank lines do not count towards the layout. */
export function contentLineCount(text: string): number {
  return splitLines(text).filter(line => line.trim() !== '').length
}

export function layoutForText(text: string): LogoLayout {
  const lines = Math.min(MAX_LINES, Math.max(1, contentLineCount(text))) as 1 | 2 | 3
  return LAYOUTS[lines]
}

/**
 * Cut the input down to the limits: at most MAX_LINES lines of at most MAX_CHARS_PER_LINE
 * characters each. Characters are counted as code points so a surrogate pair is never split.
 */
export function limitText(text: string): string {
  return splitLines(text)
    .slice(0, MAX_LINES)
    .map(line => Array.from(line).slice(0, MAX_CHARS_PER_LINE).join(''))
    .join('\n')
}

/** The text handed to the generator: blank lines and surrounding spaces removed. */
export function textForGeneration(text: string): string {
  return splitLines(text).map(line => line.trim()).filter(line => line !== '').join('\n')
}
