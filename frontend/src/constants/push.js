// What a device can be notified of (PushType in the backend). A new type needs an entry
// here, one there, and the job that sends it.
export const PUSH_TYPES = [
  { key: 'announcement', label: '系統公告' },
  { key: 'course_exam', label: '訂閱課程的新考古題' },
  { key: 'report_result', label: '回報的處理結果' },
]
