// Only opt-in usernames belong to the site. Passwords stay in the browser's manager.
const key = 'codex-rc.login-names'
type PasswordEntry = Credential & { password: string }
const PasswordEntry = (
  window as Window & {
    PasswordCredential?: new (input: { id: string; password: string }) => PasswordEntry
  }
).PasswordCredential

export function loginNames(): string[] {
  try {
    const rows = JSON.parse(localStorage.getItem(key) || '[]')
    if (Array.isArray(rows))
      return rows.filter((n) => typeof n === 'string' && n.length && n.length <= 40).slice(0, 10)
  } catch {
    /* Storage may be blocked. */
  }
  return []
}

export function updateNames(name: string, save = false) {
  const names = loginNames().filter((n) => n !== name)
  if (save) names.unshift(name)
  try {
    localStorage.setItem(key, JSON.stringify(names.slice(0, 10)))
  } catch {
    /* Never block authentication on preferences. */
  }
  return names
}

export async function saveLogin(id: string, password: string) {
  updateNames(id, true)
  try {
    if (PasswordEntry) await navigator.credentials.store(new PasswordEntry({ id, password }))
  } catch {
    /* Browser policy or the user declined saving. */
  }
}

export async function fillLogin(name: string, field: HTMLInputElement) {
  const input = field.form?.querySelector<HTMLInputElement>('[name=username]')
  if (!input) return
  input.value = name
  field.value = ''
  field.focus()
  if (!PasswordEntry) return
  try {
    const entry = await navigator.credentials.get({
      password: true,
      mediation: 'required',
    } as CredentialRequestOptions)
    // The manager may offer other accounts. Never pair two different identities.
    if (
      entry instanceof PasswordEntry &&
      entry.id === name &&
      field.isConnected &&
      !field.value &&
      input.value === name
    )
      field.value = entry.password
  } catch {
    /* Keep the ordinary autocomplete field available. */
  }
}
