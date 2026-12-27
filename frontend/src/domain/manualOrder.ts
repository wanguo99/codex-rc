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

// Keyboard and pointer gestures share the exact same visible tier. Only its
// slots can move. The caller supplies the target/epoch/thread key.
export function moveManualRow<T extends object>(
  rows: readonly T[],
  source: T,
  destination: T | number,
  key: (row: T) => string,
) {
  const indexOf = (row: T) => {
    const id = key(row)
    return rows.findIndex((item) => key(item) === id)
  }
  const from = indexOf(source)
  const to = typeof destination === 'number' ? from + destination : indexOf(destination)
  if (from < 0 || from === to || !rows[to]) return
  const order = [...rows]
  order.splice(to, 0, ...order.splice(from, 1))
  return order
}
