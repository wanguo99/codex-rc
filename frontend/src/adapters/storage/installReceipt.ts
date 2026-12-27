// This tab-local key predates v2. It contains only a server-wide install
// operation ID. Only an authorized update monitor may read or reconcile it.
const key = 'rc.pendingInstall'

export function readReceipt() {
  try {
    return sessionStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

export function writeReceipt(id: string) {
  try {
    if (id) sessionStorage.setItem(key, id)
    else sessionStorage.removeItem(key)
  } catch {
    // The monitor still retains the ID in memory when storage is disabled.
  }
}
