import { describe, expect, it } from 'vitest'
import { formatDuration } from './format'

describe('formatDuration', () => {
  const base = '2026-12-23T00:00:00'

  it('formats days, hours, minutes and seconds in Chinese', () => {
    expect(formatDuration(base, '2026-12-23T02:05:00')).toBe('2 小时 5 分钟')
    expect(formatDuration(base, '2026-12-25T05:00:00')).toBe('2 天 5 小时')
    expect(formatDuration(base, '2026-12-23T00:15:30')).toBe('15 分钟')
    expect(formatDuration(base, '2026-12-23T00:00:42')).toBe('42 秒')
  })

  it('handles missing, invalid and future timestamps safely', () => {
    expect(formatDuration(null)).toBe('-')
    expect(formatDuration('not-a-date', base)).toBe('-')
    expect(formatDuration(base, '2026-12-22T23:59:00')).toBe('0 秒')
  })
})
