// Course categories and exam types, shared by every page and dialog that shows or picks them

export const COURSE_CATEGORIES = {
  freshman: { name: '大一課程', tag: '大一', icon: 'pi pi-fw pi-book' },
  sophomore: { name: '大二課程', tag: '大二', icon: 'pi pi-fw pi-book' },
  junior: { name: '大三課程', tag: '大三', icon: 'pi pi-fw pi-book' },
  senior: { name: '大四課程', tag: '大四', icon: 'pi pi-fw pi-book' },
  graduate: { name: '研究所課程', tag: '研究所', icon: 'pi pi-fw pi-graduation-cap' },
  interdisciplinary: { name: '跨領域課程', tag: '跨領域', icon: 'pi pi-fw pi-globe' },
  general: { name: '通識課程', tag: '通識', icon: 'pi pi-fw pi-lightbulb' },
}

export const CATEGORY_OPTIONS = Object.entries(COURSE_CATEGORIES).map(([value, { name }]) => ({
  name,
  value,
}))

export function getCategoryName(category) {
  return COURSE_CATEGORIES[category]?.name || category
}

export const ARCHIVE_TYPES = {
  midterm: '期中考',
  final: '期末考',
  quiz: '小考',
  other: '其他',
}

export const ARCHIVE_TYPE_OPTIONS = Object.entries(ARCHIVE_TYPES).map(([value, name]) => ({
  name,
  value,
}))

export function getArchiveTypeName(type) {
  return ARCHIVE_TYPES[type] || type
}
