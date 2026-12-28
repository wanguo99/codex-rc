const sizeKey = 'rc.planSize'
export function remember(width?: number, height?: number) {
  try {
    if (width && height) localStorage.setItem(sizeKey, JSON.stringify([width, height]))
    else localStorage.removeItem(sizeKey)
  } catch {
    /* Storage may be disabled. */
  }
}
export function savedPlanSize() {
  try {
    const pair = JSON.parse(localStorage.getItem(sizeKey) || 'null')
    if (Array.isArray(pair) && pair.length === 2 && pair.every((n) => Number.isFinite(n) && n > 0))
      return {
        '--plan-width': Math.max(320, pair[0]) + 'px',
        '--plan-height': Math.max(210, pair[1]) + 'px',
      }
  } catch {
    /* Ignore malformed or unavailable preferences. */
  }
}
