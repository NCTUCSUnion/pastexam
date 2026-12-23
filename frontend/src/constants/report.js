// Kinds of reports and what the site calls them, as in the API
export const WRONG_ARCHIVE = 'wrong_archive'
export const MISSING_ARCHIVE = 'missing_archive'
export const SITE_ISSUE = 'site_issue'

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
