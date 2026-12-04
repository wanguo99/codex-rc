import { createApp } from 'vue'
import LocalApp from './App.vue'
import CentralApp from './CentralApp.vue'
import './style.css'
import './theme.css'
import './workspace-ui.css'

function reconnecting() {
  const root = document.querySelector('#app')
  if (!root || root.querySelector('.bootstrap-reconnecting')) return
  const shell = document.createElement('div')
  shell.className = 'login-shell bootstrap-reconnecting'
  const text = document.createElement('p')
  text.setAttribute('role', 'status')
  text.textContent = '暂时无法连接 Codex RC，正在自动重连…'
  shell.append(text)
  root.replaceChildren(shell)
}
export async function start() {
  let delay = 500
  let mode: 'local' | 'central' = 'local'
  // Do not fall back to local mode for a gateway failure. Wait for the
  // deployment marker, without requiring a page reload or credentials.
  for (;;) {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 12000)
    try {
      const response = await fetch('/api/deployment', {
        credentials: 'same-origin',
        cache: 'no-store',
        signal: controller.signal,
      })
      if (response.status !== 404) {
        if (!response.ok) throw new Error('运行模式不可用')
        const value = await response.json()
        if (!['local', 'central'].includes(value.mode)) throw new Error('运行模式不兼容')
        mode = value.mode
      }
      break
    } catch {
      reconnecting()
    } finally {
      clearTimeout(timeout)
    }
    await new Promise<void>((resolve) => setTimeout(resolve, delay))
    delay = Math.min(5000, delay * 2)
  }
  createApp(mode === 'central' ? CentralApp : LocalApp).mount('#app')
  if ('serviceWorker' in navigator && window.isSecureContext)
    void navigator.serviceWorker.register('/sw.js').catch(() => {})
}
