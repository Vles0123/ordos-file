/** Calendar dates in the company's working timezone, independent of the viewer's browser timezone. */
export function dateCN(value?: string | number | Date | null) {
  if (!value && value !== 0) return ''
  if (typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value)) return value
  const date = new Date(value)
  if (Number.isNaN(+date)) return ''
  return new Date(+date + 8 * 3600_000).toISOString().slice(0, 10)
}
export const today = () => dateCN(new Date())
export function when(value?: string | null) {
  if (!value) return '—'
  if (/^\d{4}-\d\d-\d\d$/.test(value)) return value
  const date = new Date(value)
  if (Number.isNaN(+date)) return value
  return new Date(+date + 8 * 3600_000).toISOString().slice(0, 16).replace('T',' ')
}
export const offsetDays = (n: number) => dateCN(Date.now() + n * 86400_000)
export function relativeDay(text?: string | null) {
  const day = dateCN(text)
  if (!day) return '未设日期'
  const diff = (Date.parse(day) - Date.parse(today())) / 86400_000
  return diff === 0 ? '今天' : diff === 1 ? '明天' : diff === -1 ? '昨天' : day
}
export function past(text?: string | null) {
  const d = dateCN(text)
  return Boolean(d && d < today())
}
export const pct = (n: number, total: number) => total > 0 ? Math.round(n / total * 1000) / 10 + '%' : '—'
export function matches(query: string, ...fields: unknown[]) {
  const clean = (s: string) => s.normalize('NFKC').toLowerCase().replace(/\s+/g, '')
  const terms = query.trim().split(/\s+/).map(clean).filter(Boolean)
  if (!terms.length) return true
  const text = fields.map(f => f == null ? '' : clean(String(f))).join(' ')
  return terms.every(term => text.includes(term))
}
export function textError(err: unknown): string {
  if (err instanceof Error && err.message && err.message !== 'Failed to fetch') return err.message
  return typeof err === 'string' && err ? err : '未能完成操作，请检查网络或稍后重试'
}
