import { archiveService } from '../api'
import {
  ATTACHMENT_EXTENSIONS,
  MAX_ATTACHMENTS,
  MAX_ATTACHMENT_BYTES,
} from '../constants/attachment'

// Splits picked files into those that can be added to `existing` and the reasons why the
// others cannot
export function checkAttachments(existing, files) {
  const names = new Set(existing.map((file) => file.name.toLowerCase()))
  const accepted = []
  const problems = []
  for (const file of files) {
    const name = file.name.toLowerCase()
    if (!ATTACHMENT_EXTENSIONS.some((extension) => name.endsWith(extension))) {
      problems.push(`${file.name}：不支援這種檔案`)
    } else if (file.size > MAX_ATTACHMENT_BYTES) {
      problems.push(`${file.name}：檔案超過 10MB 上限`)
    } else if (!file.size) {
      problems.push(`${file.name}：檔案是空的`)
    } else if (names.has(name)) {
      problems.push(`${file.name}：已經有同名的附件`)
    } else if (names.size >= MAX_ATTACHMENTS) {
      problems.push(`${file.name}：最多 ${MAX_ATTACHMENTS} 個附件`)
    } else {
      names.add(name)
      accepted.push(file)
    }
  }
  return { accepted, problems }
}

const ERROR_MESSAGES = {
  'File size exceeds 10MB limit': '檔案超過 10MB 上限',
  'File is empty': '檔案是空的',
  'File contains malware': '檔案未通過安全性掃描，無法上傳',
  'Attachment type is not allowed': '不支援這種檔案',
  'Invalid attachment name': '檔名太長或無法使用',
  'Too many attachments': `最多 ${MAX_ATTACHMENTS} 個附件`,
  'An attachment with this name already exists': '已經有同名的附件',
}

function describeError(error) {
  const status = error?.response?.status
  if (status === 429) return '上傳次數已達上限，請稍後再試'
  if (status === 503) return '系統忙碌中，請稍後再試'
  return ERROR_MESSAGES[error?.response?.data?.detail] ?? '發生錯誤，請稍後再試'
}

// Makes the attachments of an archive those in `files`: `saved` ones that are missing are
// deleted and picked files are added. One that fails does not stop the others. Returns
// what the archive has afterwards and what went wrong.
export async function saveAttachments(courseId, archiveId, files, { saved = [], onProgress } = {}) {
  const problems = []
  const attempt = async (name, action) => {
    try {
      return await action()
    } catch (error) {
      console.error('Attachment error:', error)
      problems.push(`${name}：${describeError(error)}`)
      return null
    }
  }

  // First, to make room for the new ones and their names
  const attachments = []
  for (const attachment of saved) {
    const kept = files.some((file) => file.id === attachment.id)
    const deleted =
      !kept &&
      (await attempt(attachment.name, () =>
        archiveService.deleteAttachment(courseId, archiveId, attachment.id)
      ))
    if (!deleted) attachments.push(attachment)
  }
  for (const file of files.filter((file) => !file.id)) {
    const response = await attempt(file.name, () =>
      archiveService.addAttachment(courseId, archiveId, file, onProgress)
    )
    if (response) attachments.push(response.data)
  }
  return { attachments, problems }
}
