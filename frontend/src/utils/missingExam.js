import { getArchiveTypeName } from '../constants/archive'

// The issue type of a report about an exam the site does not have
export const MISSING_EXAM = 'missing-exam'

// The title format of the repository's own form for these reports
export function missingExamTitle({ course, professor }) {
  return `[考古題缺失] ${course.trim()} - ${professor.trim()}`
}

export function missingExamDescription({ course, professor, year, examType, description }) {
  const lines = [
    ['課程名稱', course],
    ['授課教授', professor],
    ['年份', year],
    ['考試類型', examType && getArchiveTypeName(examType)],
    ['補充說明', description],
  ]
  return lines
    .filter(([, value]) => value?.trim())
    .map(([label, value]) => `**${label}**：${value.trim()}`)
    .join('\n\n')
}
