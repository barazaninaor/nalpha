/** Reads the words of a picture inside this browser. The picture is not sent anywhere. */
import type { Word } from './shot'

const LARGEST = 4000 // pixels a side

/** Small light text on black is hard to read, so the picture becomes large black text on white. */
const prepare = async (picture: Blob) => {
  const image = await createImageBitmap(picture)
  const scale = Math.max(Math.min(3, LARGEST / Math.max(image.width, image.height)), 0.1)
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(image.width * scale)
  canvas.height = Math.round(image.height * scale)
  const context = canvas.getContext('2d', { willReadFrequently: true })!
  context.imageSmoothingQuality = 'high'
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height)
  const { data } = pixels
  // The strongest color channel keeps green and red numbers as bright as white ones on a dark background.
  let sum = 0
  for (let i = 0; i < data.length; i += 4) sum += (data[i] + data[i + 1] + data[i + 2]) / 3
  const dark = sum / (data.length / 4) < 128
  for (let i = 0; i < data.length; i += 4) {
    const value = dark ? 255 - Math.max(data[i], data[i + 1], data[i + 2]) : Math.min(data[i], data[i + 1], data[i + 2])
    data[i] = data[i + 1] = data[i + 2] = value
  }
  context.putImageData(pixels, 0, 0)
  return canvas
}

/** The reader is about 7 MB, so it loads only when the first picture is pasted. */
export const readWords = async (picture: Blob): Promise<Word[][]> => {
  const [{ createWorker, PSM }, worker, core, language] = await Promise.all([
    import('tesseract.js'),
    import('tesseract.js/dist/worker.min.js?url'),
    import('tesseract.js-core/tesseract-core-simd-lstm.wasm.js?url'),
    import('@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz?url'),
  ])
  const absolute = (url: string) => new URL(url, location.href).href
  const canvas = await prepare(picture)
  // The library asks for <langPath>/eng.traineddata.gz, so vite.config.ts keeps that file name in the build.
  const reader = await createWorker('eng', 1, {
    workerPath: absolute(worker.default), corePath: absolute(core.default), workerBlobURL: false, cacheMethod: 'none',
    langPath: absolute(language.default).replace(/\/eng\.traineddata\.gz.*$/, ''),
  })
  try {
    await reader.setParameters({ tessedit_pageseg_mode: PSM.SPARSE_TEXT, preserve_interword_spaces: '1' })
    const { data: page } = await reader.recognize(canvas, {}, { blocks: true })
    const words = (page.blocks ?? []).flatMap((b) => b.paragraphs.flatMap((p) => p.lines.flatMap((l) => l.words)))
      .filter((w) => w.text.trim())
    return rows(words.map((w) => ({ text: w.text.trim(), x0: w.bbox.x0, x1: w.bbox.x1, y: (w.bbox.y0 + w.bbox.y1) / 2, height: w.bbox.y1 - w.bbox.y0 })))
  } finally {
    await reader.terminate()
  }
}

/** Words at the same height form one line, also when wide gaps separate the columns. */
const rows = (words: (Word & { y: number; height: number })[]) => {
  const heights = words.map((w) => w.height).sort((a, b) => a - b)
  const near = (heights[Math.floor(heights.length / 2)] ?? 20) * 0.6
  const lines: { y: number; words: Word[] }[] = []
  for (const { y, text, x0, x1 } of [...words].sort((a, b) => a.y - b.y)) {
    const last = lines.at(-1)
    if (last && y - last.y < near) last.words.push({ text, x0, x1 })
    else lines.push({ y, words: [{ text, x0, x1 }] })
  }
  return lines.map((line) => line.words.sort((a, b) => a.x0 - b.x0))
}
