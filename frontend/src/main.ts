import { createApp } from 'vue'
import LocalApp from './App.vue'
import CentralApp from './CentralApp.vue'
import './style.css'
import './theme.css'

async function start() {
  try {
    const response = await fetch('/api/deployment', { credentials: 'same-origin', cache: 'no-store' })
    // An older local server has no deployment marker. This is a client-only
    // compatibility path; a central server never mounts the v1 local API.
    let mode: 'local' | 'central' = 'local'
    if (response.status !== 404) {
      if (!response.ok) throw new Error('运行模式不可用')
      const value = await response.json()
      if (!['local', 'central'].includes(value.mode)) throw new Error('运行模式不兼容')
      mode = value.mode
    }
    createApp(mode === 'central' ? CentralApp : LocalApp).mount('#app')
    if ('serviceWorker' in navigator && window.isSecureContext)
      void navigator.serviceWorker.register('/sw.js').catch(() => {})
  } catch {
    const root = document.querySelector('#app')
    if (root) {
      const shell = document.createElement('div')
      shell.className = 'login-shell'
      const text = document.createElement('p')
      text.textContent = '无法确认服务运行模式，请检查连接后刷新。'
      const button = document.createElement('button')
      button.className = 'outline'
      button.textContent = '刷新页面'
      button.addEventListener('click', () => location.reload())
      shell.append(text, button)
      root.replaceChildren(shell)
    }
  }
}
void start()
