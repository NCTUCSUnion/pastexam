// Dates in Taiwan's time zone, whatever the device is set to

const DAY = { month: '2-digit', day: '2-digit' }
const TIME = { hour: '2-digit', minute: '2-digit' }
const SECOND = { second: '2-digit' }

// Some browsers put a narrow space between the day and the time
const format = (value, options) =>
  new Intl.DateTimeFormat('zh-TW', { timeZone: 'Asia/Taipei', hourCycle: 'h23', ...options })
    .format(new Date(value))
    .replace(/\s/g, ' ')

const YEAR = { year: 'numeric' }

export const formatFullTime = (value) => format(value, { ...YEAR, ...DAY, ...TIME, ...SECOND })

export const formatFullMinute = (value) => format(value, { ...YEAR, ...DAY, ...TIME })

// Leaves out what is the same as now: the year
export function formatTimeOfYear(value) {
  const isThisYear = format(value, YEAR) === format(Date.now(), YEAR)
  return format(value, { ...(isThisYear ? {} : YEAR), ...DAY, ...TIME, ...SECOND })
}

// Leaves out what is the same as now: the day
export function formatTimeOfDay(value) {
  const day = { ...YEAR, ...DAY }
  const isToday = format(value, day) === format(Date.now(), day)
  return format(value, { ...(isToday ? {} : DAY), ...TIME })
}
