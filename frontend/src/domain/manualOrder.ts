// Apply ranks only inside each authorized scope and priority tier. The input
// has already been sorted by the ordinary priority/recency comparator. We
// replace each scope's slots independently, avoiding a non-transitive sort
// comparator when multiple devices are present.
export function applyScopedManualOrder<T>(
  rows: readonly T[],
  scope: (row: T) => string | null,
  rank: (row: T) => number,
): T[] {
  const buckets = new Map<string, { rows: T[]; next: number }>()
  for (const row of rows) {
    const key = scope(row)
    if (key === null) continue
    let bucket = buckets.get(key)
    if (!bucket) {
      bucket = { rows: [], next: 0 }
      buckets.set(key, bucket)
    }
    bucket.rows.push(row)
  }
  for (const bucket of buckets.values()) bucket.rows.sort((a, b) => rank(a) - rank(b))
  return rows.map((row) => {
    const key = scope(row)
    if (key === null) return row
    const bucket = buckets.get(key)!
    return bucket.rows[bucket.next++]
  })
}
