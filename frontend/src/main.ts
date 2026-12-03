// Keep the HTML recovery link usable even when the application bundle is unavailable.
const retryKey = 'codex-rc.startup-retry'
async function boot() {
  try {
    const { start } = await import('./startApp')
    await start()
  } catch {
    let retry = false
    try {
      retry = sessionStorage.getItem(retryKey) !== '1'
      sessionStorage.setItem(retryKey, '1')
    } catch {
      // With storage disabled the recovery link is still available.
    }
    const root = document.getElementById('app')
    if (root) {
      const message = document.createElement('p')
      message.setAttribute('role', 'status')
      message.textContent = retry ? '工作台资源未加载，正在重试…' : '工作台资源未加载。'
      const link = document.createElement('a')
      link.href = location.href
      link.textContent = '重新加载'
      root.replaceChildren(message, link)
    }
    if (retry) window.setTimeout(() => location.reload(), 1500)
    return
  }
  try {
    sessionStorage.removeItem(retryKey)
  } catch {
    // Login persistence uses an HttpOnly cookie, independently of this flag.
  }
}
void boot()
