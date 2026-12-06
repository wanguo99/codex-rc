// The slot is a routing selector, never a credential. The session token stays
// in a Secure HttpOnly cookie restricted to the corresponding API path.
const slotParam = 'account-slot'
const pendingKey = 'codexRcFreshAccountVisit'
const legacyKey = 'codexRcLegacyAccountVisit'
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

// Only a previously established legacy entry may retain the unscoped cookie.
// A reload/back-forward navigation type alone is insufficient: boot.js may
// reload a brand-new entry before this module ran, and mobile browsers can
// restore new pages as reloads. Unknown entries must start isolated.
export function needsFreshAccountSlot() {
  if (isolatedAccountTab) return false
  const state = history.state
  if (state?.[pendingKey] === true) return true
  // The prior release wrote pendingKey:false after a verified legacy visit.
  // Keep those established entries compatible; explicit slot URLs return above.
  if (state?.[legacyKey] === true || state?.[pendingKey] === false) return false
  history.replaceState({ ...state, [pendingKey]: true }, '')
  return true
}

export function initializeFreshAccountSlot() {
  if (isolatedAccountTab) return
  const slot = newSlot()
  const url = new URL(location.href)
  url.searchParams.set(slotParam, slot)
  history.replaceState({ ...history.state, [pendingKey]: false, [legacyKey]: false }, '', url)
  accountSlot = slot
  isolatedAccountTab = true
}

export function finishLegacyAccountVisit() {
  history.replaceState({ ...history.state, [pendingKey]: false, [legacyKey]: true }, '')
}

export function openAccountTab() {
  const slot = newSlot()
  const url = new URL(location.pathname, location.origin)
  url.searchParams.set(slotParam, slot)
  window.open(url.href, '_blank', 'noopener,noreferrer')
}
