export function apiError(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((e) => `${e.loc?.slice(1).join('.')}: ${e.msg}`).join('；')
  return error instanceof Error ? error.message : '请求失败，请稍后重试'
}
