// Shown when an admin moved or deleted an exam that is still open here
export const ARCHIVE_GONE = '這份考古題可能已被移動或刪除'

// By its text: a file or a discussion message that is gone answers with 404 too
export const isArchiveGone = (error) => error?.response?.data?.detail === 'Archive not found'
