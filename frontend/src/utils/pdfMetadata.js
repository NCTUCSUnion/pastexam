// Removes the author and the like from a document of pdf-lib, so that uploads stay
// anonymous. A PDF keeps them in two places: in fields of its own and as XMP, which the
// document, its pages and its images can each have.
export function removePdfMetadata(pdfDoc, { PDFDict, PDFName, PDFStream }) {
  pdfDoc.setTitle('')
  pdfDoc.setAuthor('')
  pdfDoc.setSubject('')
  pdfDoc.setKeywords([])
  pdfDoc.setProducer('')
  pdfDoc.setCreator('')
  pdfDoc.setCreationDate(new Date())
  pdfDoc.setModificationDate(new Date())

  const { context } = pdfDoc
  const metadata = PDFName.of('Metadata')
  for (const [ref, object] of context.enumerateIndirectObjects()) {
    const dict = object instanceof PDFStream ? object.dict : object
    if (!(dict instanceof PDFDict)) continue
    if (dict.get(PDFName.of('Type')) === metadata) context.delete(ref)
    else dict.delete(metadata)
  }
}
