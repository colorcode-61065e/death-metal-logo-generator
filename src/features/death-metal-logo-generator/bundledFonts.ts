/**
 * Fonts served with the page. All of them are under the SIL Open Font License 1.1. The files are
 * unchanged copies from google/fonts (ofl/), except Grenze ExtraBold: google/fonts only has the
 * variable font, so the static file comes from the designers' repository (Omnibus-Type/Grenze,
 * fonts/ttf). OFL.txt sits next to each font file. The folder carries a version (v2) because the
 * file names have no content hash: a changed font goes into a new folder.
 */
export const FONT_BASE_PATH = '/fonts/v2'

export interface BundledFont {
  readonly id: string
  readonly name: string
  readonly file: string
  readonly copyright: string
}

export const BUNDLED_FONTS: readonly BundledFont[] = [
  {
    id: 'jolly-lodger',
    name: 'Jolly Lodger',
    file: 'jolly-lodger/JollyLodger-Regular.ttf',
    copyright: 'Copyright (c) 2012, Font Diner',
  },
  {
    id: 'caesar-dressing',
    name: 'Caesar Dressing',
    file: 'caesar-dressing/CaesarDressing-Regular.ttf',
    copyright: 'Copyright (c) 2011, Open Window',
  },
  {
    id: 'mouse-memoirs',
    name: 'Mouse Memoirs',
    file: 'mouse-memoirs/MouseMemoirs-Regular.ttf',
    copyright: 'Copyright (c) 2012, Brian J. Bonislawsky DBA Astigmatic (AOETI)',
  },
  {
    id: 'amarante',
    name: 'Amarante',
    file: 'amarante/Amarante-Regular.ttf',
    copyright: 'Copyright (c) 2012, Sorkin Type Co',
  },
  {
    id: 'new-rocker',
    name: 'New Rocker',
    file: 'new-rocker/NewRocker-Regular.ttf',
    copyright: 'Copyright (c) 2011, Pablo Impallari, Brenda Gallo, Rodrigo Fuenzalida',
  },
  {
    id: 'metal-mania',
    name: 'Metal Mania',
    file: 'metal-mania/MetalMania-Regular.ttf',
    copyright: 'Copyright (c) 2012, Open Window',
  },
  {
    id: 'caveat-brush',
    name: 'Caveat Brush',
    file: 'caveat-brush/CaveatBrush-Regular.ttf',
    copyright: 'Copyright 2015 Google Inc. All Rights Reserved',
  },
  {
    id: 'germania-one',
    name: 'Germania One',
    file: 'germania-one/GermaniaOne-Regular.ttf',
    copyright: 'Copyright (c) 2011, John Vargas Beltrán',
  },
  {
    id: 'lacquer',
    name: 'Lacquer',
    file: 'lacquer/Lacquer-Regular.ttf',
    copyright: 'Copyright 2019 The Lacquer Project Authors',
  },
  {
    id: 'girassol',
    name: 'Girassol',
    file: 'girassol/Girassol-Regular.ttf',
    copyright: 'Copyright 2019 The Girassol Project Authors',
  },
  {
    id: 'grenze',
    name: 'Grenze ExtraBold',
    file: 'grenze/Grenze-ExtraBold.ttf',
    copyright: 'Copyright 2019, The Grenze Project Authors',
  },
  {
    id: 'covered-by-your-grace',
    name: 'Covered By Your Grace',
    file: 'covered-by-your-grace/CoveredByYourGrace.ttf',
    copyright: 'Copyright (c) 2010, Kimberly Geswein',
  },
]

export function bundledFontUrl(font: BundledFont): string {
  return `${FONT_BASE_PATH}/${font.file}`
}

export function bundledFontLicenseUrl(font: BundledFont): string {
  return `${FONT_BASE_PATH}/${font.file.split('/')[0]}/OFL.txt`
}

export function findBundledFont(id: string): BundledFont | undefined {
  return BUNDLED_FONTS.find(font => font.id === id)
}
