// The slot is a routing selector, never a credential. The session token stays
// in a Secure HttpOnly cookie restricted to the corresponding API path.
const slotParam = 'account-slot'
const pendingKey = 'codexRcFreshAccountVisit'
const legacyKey = 'codexRcLegacyAccountVisit'
const entrySlotKey = 'codexRcAccountSlot'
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

// Login continuity belongs to the established history entry, not to a URL
// that may have been copied into a new tab. Navigation Timing alone cannot
// distinguish a new visit from boot.js's recovery reload.
export function needsFreshAccountSlot() {
  const state = history.state
  if (isolatedAccountTab) {
    if (
      accountSlot !== 'invalid' &&
      (state?.[entrySlotKey] === accountSlot ||
        // Migrate entries initialized by older releases on their next reload.
        (state?.[entrySlotKey] === undefined &&
          state?.[pendingKey] === false &&
          state?.[legacyKey] === false))
    ) {
      history.replaceState({ ...state, [entrySlotKey]: accountSlot }, '')
      return false
    }
    // A fresh entry with a copied or invalid selector must not read its login.
    history.replaceState({ ...state, [pendingKey]: true, [entrySlotKey]: null }, '')
    return true
  }
  if (state?.[pendingKey] === true) return true
  // Compatibility with explicitly established legacy, unscoped entries.
  if (state?.[legacyKey] === true || state?.[pendingKey] === false) return false
  history.replaceState({ ...state, [pendingKey]: true }, '')
  return true
}

export function initializeFreshAccountSlot() {
  const slot = newSlot()
  const url = new URL(location.href)
  url.searchParams.set(slotParam, slot)
  history.replaceState(
    { ...history.state, [pendingKey]: false, [legacyKey]: false, [entrySlotKey]: slot },
    '',
    url,
  )
  accountSlot = slot
  isolatedAccountTab = true
}

export function finishLegacyAccountVisit() {
  history.replaceState({ ...history.state, [pendingKey]: false, [legacyKey]: true, [entrySlotKey]: null }, '')
}
