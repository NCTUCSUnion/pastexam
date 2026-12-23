// Notices shown to users are either important (danger) or normal
export const getNotificationTagSeverity = (value) => (value === 'danger' ? 'danger' : 'info')

export const getNotificationSeverityLabel = (value) => (value === 'danger' ? '重要' : '一般')
