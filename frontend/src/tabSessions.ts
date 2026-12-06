// The slot is a routing selector, never a credential. The session token stays
// in a Secure HttpOnly cookie restricted to the corresponding API path.
const slotParam = 'account-slot'
const pendingKey = 'codexRcFreshAccountVisit'
const requested = typeof location === 'undefined' ? null : new URLSearchParams(location.search).get(slotParam)
export let accountSlot = requested === null ? null : /^[0-9a-f]{32}$/.test(requested) ? requested : 'invalid'
export let isolatedAccountTab = accountSlot !== null

export function tabApiPath(path: string) {
  return accountSlot && path.startsWith('/api/v2/')
    ? '/api/v2/tabs/' + accountSlot + path.slice('/api/v2'.length)
    : path
}

function newSlot() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) =>
    value.toString(16).padStart(2, '0'),
  ).join('')
}

// Legacy unscoped tabs already open at deployment retain their login on reload.
// New visits to the plain address always start from a new independent workspace.
export function needsFreshAccountSlot() {
  if (isolatedAccountTab) return false
  if (history.state?.[pendingKey] === true) return true
  const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined
  if (navigation?.type === 'reload' || navigation?.type === 'back_forward') return false
  // Remember an unfinished new visit across reloads when the service is briefly unavailable.
  history.replaceState({ ...history.state, [pendingKey]: true }, '')
  return true
}

export function initializeFreshAccountSlot() {
  if (isolatedAccountTab) return
  const slot = newSlot()
  const url = new URL(location.href)
  url.searchParams.set(slotParam, slot)
  history.replaceState({ ...history.state, [pendingKey]: false }, '', url)
  accountSlot = slot
  isolatedAccountTab = true
}

export function finishLegacyAccountVisit() {
  history.replaceState({ ...history.state, [pendingKey]: false }, '')
}

export function openAccountTab() {
  const slot = newSlot()
  const url = new URL(location.pathname, location.origin)
  url.searchParams.set(slotParam, slot)
  window.open(url.href, '_blank', 'noopener,noreferrer')
}
