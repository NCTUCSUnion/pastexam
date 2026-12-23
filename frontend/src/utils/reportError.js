// Why a report could not be sent, for the toast
export function describeReportError(error) {
  const status = error?.response?.status
  if (status === 429) return '回報次數已達上限，請稍後再試'
  if (status === 404) return '這份考古題可能已被移動或刪除'
  return '發生錯誤，請稍後再試'
}
