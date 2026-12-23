// Turns records of the operation log into the texts the admin page shows
import { getArchiveTypeName, getCategoryName } from '../constants/archive'
import { formatFullMinute } from './taiwanTime'

const ACTIONS = {
  login: '登入',
  logout: '登出',
  download: '下載考古題',
  upload_archive: '上傳考古題',
  update_archive: '修改考古題',
  delete_archive: '刪除考古題',
  create_course: '新增課程',
  update_course: '修改課程',
  delete_course: '刪除課程',
  create_user: '新增使用者',
  update_user: '修改使用者',
  suspend_user: '停權使用者',
  restore_user: '恢復使用者',
  create_notification: '新增公告',
  update_notification: '修改公告',
  delete_notification: '刪除公告',
}

export const ACTION_OPTIONS = Object.entries(ACTIONS).map(([value, name]) => ({ name, value }))

export const getActionName = (action) => ACTIONS[action] ?? action

const PROVIDERS = { local: '帳號密碼', nycu: 'NYCU', google: 'Google' }

export const getProviderName = (provider) => PROVIDERS[provider] ?? '—'

// Reasons that are about one file, to be read after its name
const FILE_PROBLEMS = {
  'File contains malware': '未通過安全性掃描',
  'PDF contains scripts or attachments': '含有程式碼或附件',
  'File is not a valid PDF': '不是有效的 PDF',
  'Only PDF files are allowed': '不是 PDF 檔案',
  'File size exceeds 10MB limit': '超過 10MB 上限',
  'File is empty': '是空的',
  'Attachment type is not allowed': '不是支援的檔案類型',
  'Invalid attachment name': '檔名太長或無法使用',
}

const REASONS = {
  wrong_password: '密碼錯誤',
  unknown_account: '帳號不存在',
  no_password: '此帳號不使用密碼登入',
  too_many_attempts: '失敗次數過多',
  suspended: '帳號已停權',
  denied: '已取消授權',
  state: '登入逾時',
  provider: '登入服務無法使用',
  conflict: '名稱或信箱已被其他帳號使用',
  domain: '不是學校的 Google 帳號',
  code: '登入連結已失效',
  'Upload limit reached, please try again later': '上傳次數已達上限',
  'Too many uploads are being checked, please try again later': '系統忙碌中',
  'Virus scan is unavailable, please try again later': '無法進行安全性掃描',
  'Upload cancelled': '已取消上傳',
  'Failed to upload file': '系統錯誤',
  'Attachment not found': '附件已失效',
  'Too many attachments': '附件過多',
  'An attachment with this name already exists': '附件名稱重複',
  'Course name cannot be empty': '課程名稱空白',
  'Professor cannot be empty': '授課教授空白',
  'Archive name cannot be empty': '考試名稱空白',
  'User not found': '使用者不存在',
}

const fileAtFault = ({ reason, files = [] }) =>
  files.find((file) => file.reason === reason) ?? files[0]

// Why it failed, for the detail dialog
export function describeReason({ details }) {
  const problem = FILE_PROBLEMS[details.reason]
  if (!problem) return REASONS[details.reason] ?? details.reason ?? '—'
  return `${fileAtFault(details)?.attachment ? '有附件' : '檔案'}${problem}`
}

const FIELDS = {
  course: '課程',
  category: '分類',
  name: '名稱',
  professor: '授課教授',
  academic_year: '學年',
  archive_type: '類型',
  has_answers: '附解答',
  attachments: '附件',
  email: '電子郵件',
  is_admin: '管理員權限',
  password: '密碼',
  nickname: '暱稱',
  title: '標題',
  body: '內容',
  severity: '重要程度',
  is_active: '啟用',
  starts_at: '生效時間',
  ends_at: '結束時間',
}

const FORMATS = {
  category: getCategoryName,
  archive_type: getArchiveTypeName,
  severity: (value) => ({ info: '一般', danger: '重要' })[value] ?? value,
  starts_at: formatFullMinute,
  ends_at: formatFullMinute,
}

function formatValue(field, value) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return FORMATS[field]?.(value) ?? value
}

const getFieldName = (field) => FIELDS[field] ?? field

// Rows of the before and after table. A changed password has no values.
export const describeChanges = ({ details }) =>
  (details.changes ?? []).map(({ field, old, new: value }) => ({
    field: getFieldName(field),
    old: formatValue(field, old),
    new: formatValue(field, value),
  }))

function summarizeChange({ field, new: value }) {
  if (field === 'is_admin') return value ? '設為管理員' : '取消管理員'
  return getFieldName(field)
}

// The 內容 column
export function summarize(record) {
  const { action, details, file_count: fileCount } = record
  if (action === 'login') {
    const provider = getProviderName(details.provider)
    return record.success ? provider : `${provider}，${describeReason(record)}`
  }
  if (!record.success) {
    const problem = FILE_PROBLEMS[details.reason]
    return problem ? `${fileAtFault(details)?.name} ${problem}` : describeReason(record)
  }
  if (details.changes) return details.changes.map(summarizeChange).join('、')
  if (action === 'download') {
    if (details.attachment) return `附件 ${details.attachment}`
    return record.target_type === 'course' ? `${fileCount} 份` : '—'
  }
  if (action === 'upload_archive') {
    const attachments = details.files.filter((file) => file.attachment).length
    return attachments ? `附件 ${attachments} 個` : '—'
  }
  if (action === 'create_course') return getCategoryName(details.category)
  if (action === 'delete_course' && details.archives.length) {
    return `考古題 ${details.archives.length} 份`
  }
  if (action === 'create_user' && details.is_admin) return '管理員'
  return '—'
}

const SCAN_RESULTS = { passed: '通過', failed: '未通過', unscanned: '未掃描' }

export const getScanResultName = (result) => SCAN_RESULTS[result] ?? result
