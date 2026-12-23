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

// What the server answers when something is wrong with the file itself
const REFUSALS = {
  'File size exceeds 10MB limit': '檔案超過 10MB 上限',
  'File is empty': '檔案是空的',
  'File contains malware': '未通過安全性掃描',
  'Attachment type is not allowed': '不支援這種檔案',
  'Invalid attachment name': '檔名太長或無法使用',
}

// Uploads the picked files among `files`, so that an archive can be saved with them.
// Returns the list with { id, name, size } in their place. Files the server refuses come
// first, as { name, size, problem }. Anything else that goes wrong is thrown.
// `exam` is what the files are for: { archive_name } or, for a saved one, { archive_id }.
export async function uploadAttachments(files, exam, onProgress, signal) {
  // Files with the same key are one upload in the operation log
  const context = { upload_key: `${Date.now()}-${Math.random().toString(36).slice(2)}`, ...exam }
  const uploaded = []
  const refused = []
  for (const file of files) {
    if (file.id) {
      uploaded.push(file)
      continue
    }
    try {
      const { data } = await archiveService.uploadAttachment(file, onProgress, signal, context)
      uploaded.push(data)
    } catch (error) {
      const problem = REFUSALS[error?.response?.data?.detail]
      if (!problem) throw error
      refused.push({ name: file.name, size: file.size, problem })
    }
  }
  return [...refused, ...uploaded]
}

export const hasProblem = (files) => files.some((file) => file.problem)

// For the `attachment_ids` field
export const attachmentIds = (files) => JSON.stringify(files.map((file) => file.id))
