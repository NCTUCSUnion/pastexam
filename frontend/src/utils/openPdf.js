import { GlobalWorkerOptions, getDocument } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import jbig2Url from 'pdfjs-dist/wasm/jbig2.wasm?url'
import openjpegUrl from 'pdfjs-dist/wasm/openjpeg.wasm?url'

// Served by ourselves, so that it always matches the version of pdf.js
GlobalWorkerOptions.workerSrc = workerUrl

// Scans in JBIG2, CCITT or JPEG 2000 stay blank without these. pdf.js asks for them
// by name when a page needs one.
const DECODERS = { 'jbig2.wasm': jbig2Url, 'openjpeg.wasm': openjpegUrl }

class DecoderFiles {
  async fetch({ filename }) {
    const url = DECODERS[filename]
    if (!url) throw new Error(`pdf.js asked for ${filename}, which is not served`)
    const response = await fetch(url)
    if (!response.ok) throw new Error(`Could not load ${filename}: ${response.status}`)
    return new Uint8Array(await response.arrayBuffer())
  }
}

export const openPdf = (url) => getDocument({ url, BinaryDataFactory: DecoderFiles })
