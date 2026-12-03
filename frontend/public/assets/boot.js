// Runs independently of the fingerprinted module so a stale entry can recover.
window.addEventListener(
  'error',
  (event) => {
    const script = event.target
    if (!(script instanceof HTMLScriptElement) || script.type !== 'module') return
    const recover = () => {
      const shell = document.querySelector('[data-codex-startup]')
      if (!shell) return
      let retry = false
      try {
        retry = sessionStorage.getItem('codex-rc.startup-retry') !== '1'
        if (retry) sessionStorage.setItem('codex-rc.startup-retry', '1')
      } catch {
        // The permanent reload link also works without browser storage.
      }
      const message = shell.querySelector('[role=status]')
      if (message)
        message.textContent = retry ? '工作台入口加载失败，正在重试…' : '工作台入口加载失败，请重新加载。'
      if (retry) window.setTimeout(() => location.reload(), 1500)
    }
    if (document.readyState === 'loading')
      document.addEventListener('DOMContentLoaded', recover, { once: true })
    else recover()
  },
  true,
)
