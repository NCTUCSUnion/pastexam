import { describe, it, expect } from 'vitest'
import {
  COURSE_CATEGORIES,
  CATEGORY_OPTIONS,
  ARCHIVE_TYPE_OPTIONS,
  getCategoryName,
  getArchiveTypeName,
} from '@/constants/archive.js'

describe('constants/archive', () => {
  it('lists the categories and exam types in display order', () => {
    expect(CATEGORY_OPTIONS.map((o) => o.value)).toEqual(Object.keys(COURSE_CATEGORIES))
    expect(CATEGORY_OPTIONS[0]).toEqual({ name: '大一課程', value: 'freshman' })
    expect(ARCHIVE_TYPE_OPTIONS.map((o) => o.value)).toEqual(['midterm', 'final', 'quiz', 'other'])
  })

  it('names known codes and passes unknown ones through', () => {
    expect(getCategoryName('general')).toBe('通識課程')
    expect(getCategoryName('unknown')).toBe('unknown')
    expect(getArchiveTypeName('quiz')).toBe('小考')
    expect(getArchiveTypeName('oral')).toBe('oral')
  })
})
