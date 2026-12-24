import * as pdfLib from 'pdf-lib'
import { describe, expect, it } from 'vitest'
import { removePdfMetadata } from '@/utils/pdfMetadata.js'

const { PDFDocument, PDFName } = pdfLib

const text = (bytes) => new TextDecoder('latin1').decode(bytes)

describe('removePdfMetadata', () => {
  it('leaves the author nowhere in the file', async () => {
    const source = await PDFDocument.create()
    source.setAuthor('Known Author')
    const xmp = () =>
      source.context.register(
        source.context.stream('<dc:creator>Known Author</dc:creator>', {
          Type: 'Metadata',
          Subtype: 'XML',
        })
      )
    source.catalog.set(PDFName.of('Metadata'), xmp())
    source.addPage().node.set(PDFName.of('Metadata'), xmp())
    const options = { useObjectStreams: false }
    const before = await source.save(options)
    expect(text(before).match(/<dc:creator>/g)).toHaveLength(2)

    const pdfDoc = await PDFDocument.load(before)
    removePdfMetadata(pdfDoc, pdfLib)
    const after = await pdfDoc.save(options)

    expect(text(after)).not.toMatch(/Metadata|dc:creator/)
    const cleaned = await PDFDocument.load(after)
    expect(cleaned.getAuthor()).toBe('')
    expect(cleaned.getPageCount()).toBe(1)
  })
})
