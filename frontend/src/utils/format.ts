export function formatDateTime(
  value: string | number | Date | null | undefined
): string {
  if (!value) {
    return '-'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return String(value)
  }
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  const h = String(date.getHours()).padStart(2, '0')
  const min = String(date.getMinutes()).padStart(2, '0')
  const s = String(date.getSeconds()).padStart(2, '0')
  return `${y}-${m}-${d} ${h}:${min}:${s}`
}


/**
 * 将时间格式化为中文持续时长，例如“2 天 3 小时”“15 分钟”。
 * 用于登录态等“开始时间 → 当前时间”的会话时长展示。
 */
export function formatDuration(
  from: string | number | Date | null | undefined,
  now: string | number | Date = new Date()
): string {
  if (!from) return '-'
  const start = new Date(from)
  const end = new Date(now)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return '-'
  const seconds = Math.max(0, Math.floor((end.getTime() - start.getTime()) / 1000))
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const secs = seconds % 60
  if (days > 0) return hours > 0 ? `${days} 天 ${hours} 小时` : `${days} 天`
  if (hours > 0) return minutes > 0 ? `${hours} 小时 ${minutes} 分钟` : `${hours} 小时`
  if (minutes > 0) return `${minutes} 分钟`
  return `${secs} 秒`
}
