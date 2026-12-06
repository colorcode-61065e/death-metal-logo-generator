/** SVG and PNG downloads. The PNG is drawn by the browser's canvas; nothing leaves the device. */

export const PNG_WIDTH = 2000

export function svgSize(svg: string): { width: number, height: number } {
  const match = /viewBox="\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)\s*"/.exec(svg)
  if (match === null) throw new Error('The SVG has no viewBox.')
  return { width: Number(match[1]), height: Number(match[2]) }
}

export async function svgToPngBlob(svg: string, width = PNG_WIDTH): Promise<Blob> {
  const size = svgSize(svg)
  const height = Math.round(width * size.height / size.width)
  // Give the SVG an explicit pixel size so every browser rasterizes it at the target resolution.
  const sized = svg.replace('<svg ', `<svg width="${width}" height="${height}" `)
  const url = URL.createObjectURL(new Blob([sized], { type: 'image/svg+xml' }))
  try {
    const image = new Image()
    image.decoding = 'async'
    image.src = url
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (context === null) throw new Error('Canvas 2D is not available.')
    context.drawImage(image, 0, 0, width, height)
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(blob => blob === null ? reject(new Error('PNG encoding failed.')) : resolve(blob), 'image/png')
    })
  } finally {
    URL.revokeObjectURL(url)
  }
}

export function downloadBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
