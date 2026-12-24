// Kinds of reports and what the site calls them, as in the API
export const WRONG_ARCHIVE = 'wrong_archive'
export const MISSING_ARCHIVE = 'missing_archive'
export const SITE_ISSUE = 'site_issue'
// Noticed by the site itself
export const ORIENTATION = 'orientation'
export const PROCESSING_FAILED = 'processing_failed'
export const DOWNLOADS = 'downloads'

export const WRONG_ARCHIVE_REASONS = [
  { label: '年份或類型標錯', value: 'year_or_type' },
  { label: '內容不清楚', value: 'unclear' },
  { label: '缺頁或方向錯誤', value: 'pages' },
  { label: '其他', value: 'other' },
]

export const SITE_ISSUE_KINDS = [
  { label: 'Bug / 程式錯誤', value: 'bug' },
  { label: '功能建議', value: 'enhancement' },
  { label: '效能問題', value: 'performance' },
  { label: 'UI/UX 問題', value: 'ui-ux' },
  { label: '其他問題', value: 'question' },
]

export const REVIEW_ITEM_TYPES = {
  [WRONG_ARCHIVE]: { label: '考古題有誤', severity: 'info' },
  [MISSING_ARCHIVE]: { label: '考古題缺失', severity: 'info' },
  [SITE_ISSUE]: { label: '網站問題', severity: 'info' },
  [ORIENTATION]: { label: '方向待確認', severity: 'warn' },
  [PROCESSING_FAILED]: { label: '處理失敗', severity: 'danger' },
  [DOWNLOADS]: { label: '下載量異常', severity: 'warn' },
}

const FAILED_STEPS = {
  compress: '壓縮失敗',
  turn: '方向判斷失敗',
  ocr: '文字辨識失敗',
  check: '處理後的檔案未通過檢查',
  interrupted: '處理中斷',
  rotate: '方向校正失敗',
}

export function describeFailure({ failed = [], kept_original: kept }) {
  const steps = failed.map((step) => FAILED_STEPS[step] ?? step).join('、')
  return kept ? `${steps}，已保留原始檔案` : steps
}

export function getReviewItemType(type) {
  return REVIEW_ITEM_TYPES[type] ?? { label: type, severity: 'secondary' }
}

// What a report is about in a few words: the reason, the kind of issue or a missing exam
export function getReportReason({ type, reason }) {
  if (type === MISSING_ARCHIVE) return REVIEW_ITEM_TYPES[MISSING_ARCHIVE].label
  const options = type === WRONG_ARCHIVE ? WRONG_ARCHIVE_REASONS : SITE_ISSUE_KINDS
  return options.find((option) => option.value === reason)?.label ?? reason ?? ''
}
