// The slot is a routing selector, never a credential. The session token stays
// in a Secure HttpOnly cookie restricted to the corresponding API path.
const slotParam = 'account-slot'
const requested = typeof location === 'undefined' ? null : new URLSearchParams(location.search).get(slotParam)
export const accountSlot =
  requested === null ? null : /^[0-9a-f]{32}$/.test(requested) ? requested : 'invalid'
export const isolatedAccountTab = accountSlot !== null

export function tabApiPath(path: string) {
  return accountSlot && path.startsWith('/api/v2/')
    ? '/api/v2/tabs/' + accountSlot + path.slice('/api/v2'.length)
    : path
}

export function openAccountTab() {
  const slot = Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) =>
    value.toString(16).padStart(2, '0'),
  ).join('')
  const url = new URL(location.pathname, location.origin)
  url.searchParams.set(slotParam, slot)
  window.open(url.href, '_blank', 'noopener,noreferrer')
}
