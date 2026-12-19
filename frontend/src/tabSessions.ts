// The slot is a routing selector, never a credential. The session token stays
// in a Secure HttpOnly cookie restricted to the corresponding API path.
const slotParam = 'account-slot'
const entrySlotKey = 'codexRcAccountSlot'
const requested = typeof location === 'undefined' ? null : new URLSearchParams(location.search).get(slotParam)
const established =
  requested && /^[0-9a-f]{32}$/.test(requested) && history.state?.[entrySlotKey] === requested
export const accountSlot = established ? requested : newSlot()

export function tabApiPath(path: string) {
  if (!path.startsWith('/api/v2/')) throw new Error('不支持的 API 路径。')
  return '/api/v2/tabs/' + accountSlot + path.slice('/api/v2'.length)
}

function newSlot() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) =>
    value.toString(16).padStart(2, '0'),
  ).join('')
}

// A copied URL without the exact history entry never inherits another tab's login.
export function needsFreshAccountSlot() {
  return !established
}

export function initializeFreshAccountSlot() {
  const url = new URL(location.href)
  url.searchParams.set(slotParam, accountSlot)
  history.replaceState({ ...history.state, [entrySlotKey]: accountSlot }, '', url)
}
