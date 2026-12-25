// The password manager owns both the picker and any persistent credentials.
type Password = Credential & { password: string }

function passwordType() {
  if (!window.isSecureContext || window.top !== window) return
  return (
    window as Window & {
      PasswordCredential?: new (data: { id: string; password: string }) => Password
    }
  ).PasswordCredential
}

export async function offerPassword(id: string, password: string) {
  try {
    const Entry = passwordType()
    if (Entry) await navigator.credentials.store(new Entry({ id, password }))
  } catch {
    // Saving may be blocked or declined. Authentication already succeeded.
  }
}

export async function choosePassword(event: MouseEvent) {
  const field = event.currentTarget
  if (!event.isTrusted || !(field instanceof HTMLInputElement) || field.value) return
  const form = field.form
  const user = form?.elements.namedItem('username')
  if (!form || !(user instanceof HTMLInputElement)) return
  const Entry = passwordType()
  if (!Entry) return
  const original = user.value
  const controller = new AbortController()
  const cancel = () => controller.abort()
  form.addEventListener('input', cancel)
  form.addEventListener('submit', cancel)
  try {
    const entry = await navigator.credentials.get({
      password: true,
      mediation: 'required',
      signal: controller.signal,
    } as CredentialRequestOptions)
    if (
      controller.signal.aborted ||
      !(entry instanceof Entry) ||
      !field.isConnected ||
      field.value ||
      user.value !== original
    )
      return
    user.value = entry.id
    field.value = entry.password
  } catch {
    // Manual entry and normal browser autofill remain available.
  } finally {
    form.removeEventListener('input', cancel)
    form.removeEventListener('submit', cancel)
  }
}
