// Unique professor names in a course's archives, sorted
export function professorsOf(archives) {
  return Array.from(new Set(archives.map((archive) => archive.professor).filter(Boolean))).sort()
}
