// Keep the already painted public shell in place when deployment or bundle
// loading fails. The recovery link remains usable without the Vue application.
export function updateStartupMessage(message: string) {
  const root = document.getElementById('app')
  if (!root) return
  const existing = root.querySelector('[data-codex-startup] [role="status"]')
  if (existing) {
    existing.textContent = message
    return
  }
  // A failed mount may have removed the original HTML.
  const shell = document.createElement('main')
  shell.setAttribute('data-codex-startup', '')
  shell.setAttribute('aria-label', 'Codex RC')
  const brand = document.createElement('strong')
  brand.textContent = 'Codex RC'
  const text = document.createElement('p')
  text.setAttribute('role', 'status')
  text.textContent = message
  const link = document.createElement('a')
  link.href = ''
  link.textContent = '重新加载'
  shell.append(brand, text, link)
  root.replaceChildren(shell)
}
