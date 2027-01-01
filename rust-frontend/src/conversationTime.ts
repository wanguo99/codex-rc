// One render can format thousands of timestamps. Share each formatter only
// through the synchronous batch, so later renders see a changed local time zone.
function formatter(options: Intl.DateTimeFormatOptions) {
  let format: ((date: Date) => string) | undefined
  return (date: Date) => {
    if (!format) {
      format = new Intl.DateTimeFormat('zh-CN', options).format
      queueMicrotask(() => (format = undefined))
    }
    return format(date)
  }
}

const day = { month: '2-digit', day: '2-digit' } as const
const time = { hour: '2-digit', minute: '2-digit', hour12: false } as const
const clock = formatter(time)
const monthDay = formatter(day)
const yearDay = formatter({ ...day, year: 'numeric' })

export function briefTime(date: Date, showYear = false) {
  const now = new Date()
  const label = clock(date)
  if (date.toDateString() === now.toDateString()) return label
  return (showYear && date.getFullYear() !== now.getFullYear() ? yearDay : monthDay)(date) + ' ' + label
}

export const messageTime = formatter({
  ...day,
  ...time,
  year: 'numeric',
  second: '2-digit',
  timeZoneName: 'short',
})

export const sessionTime = formatter({
  year: 'numeric',
  month: 'numeric',
  day: 'numeric',
  hour: 'numeric',
  minute: 'numeric',
  second: 'numeric',
  hour12: false,
})
