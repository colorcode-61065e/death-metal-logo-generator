/**
 * Fonts served with the page. All of them are under the SIL Open Font License 1.1 and come from
 * google/fonts (ofl/). OFL.txt sits next to each font file. The folder carries a version (v1)
 * because the file names have no content hash: a changed font goes into a new folder.
 */
export const FONT_BASE_PATH = '/apps/death-metal-logo-generator/fonts/v1'

export interface BundledFont {
  readonly id: string
  readonly name: string
  readonly file: string
  readonly copyright: string
}

export const BUNDLED_FONTS: readonly BundledFont[] = [
  {
    id: 'pirata-one',
    name: 'Pirata One',
    file: 'pirata-one/PirataOne-Regular.ttf',
    copyright: 'Copyright (c) 2012, Rodrigo Fuenzalida, Nicolas Massi',
  },
  {
    id: 'new-rocker',
    name: 'New Rocker',
    file: 'new-rocker/NewRocker-Regular.ttf',
    copyright: 'Copyright (c) 2011, Pablo Impallari, Brenda Gallo, Rodrigo Fuenzalida',
  },
  {
    id: 'unifraktur-maguntia',
    name: 'UnifrakturMaguntia',
    file: 'unifraktur-maguntia/UnifrakturMaguntia-Book.ttf',
    copyright: "Copyright (c) 2010, j. 'mach' wust; Copyright (c) 2009, Peter Wiegel",
  },
  {
    id: 'metal-mania',
    name: 'Metal Mania',
    file: 'metal-mania/MetalMania-Regular.ttf',
    copyright: 'Copyright (c) 2012, Open Window',
  },
]

export const DEFAULT_FONT_ID = 'pirata-one'

export function bundledFontUrl(font: BundledFont): string {
  return `${FONT_BASE_PATH}/${font.file}`
}

export function bundledFontLicenseUrl(font: BundledFont): string {
  return `${FONT_BASE_PATH}/${font.file.split('/')[0]}/OFL.txt`
}

export function findBundledFont(id: string): BundledFont | undefined {
  return BUNDLED_FONTS.find(font => font.id === id)
}
