import { createApp } from 'vue'
import { DeploymentIncompatible, discoverDeployment } from './adapters/deployment'
import type { DeploymentMode } from './domain/scope'
import LocalApp from './App.vue'
import CentralApp from './CentralApp.vue'
import './style.css'
import './theme.css'
import './workspace-ui.css'

function reconnecting(message = '暂时无法连接 Codex RC，正在自动重连…') {
  const root = document.querySelector('#app')
  if (!root) return
  const existing = root.querySelector('.bootstrap-reconnecting p')
  if (existing) {
    existing.textContent = message
    return
  }
  const shell = document.createElement('div')
  shell.className = 'login-shell bootstrap-reconnecting'
  const text = document.createElement('p')
  text.setAttribute('role', 'status')
  text.textContent = message
  shell.append(text)
  root.replaceChildren(shell)
}
export async function start() {
  // The public offline shell is independent of authenticated deployment reads.
  if ('serviceWorker' in navigator && window.isSecureContext)
    void navigator.serviceWorker.register('/sw.js').catch(() => {})
  let delay = 500
  let mode: DeploymentMode
  // Do not fall back to local mode for a gateway failure. Wait for the
  // deployment marker, without requiring a page reload or credentials.
  for (;;) {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 12000)
    try {
      mode = await discoverDeployment(controller.signal)
      break
    } catch (error) {
      reconnecting(error instanceof DeploymentIncompatible ? error.message : undefined)
    } finally {
      clearTimeout(timeout)
    }
    await new Promise<void>((resolve) => setTimeout(resolve, delay))
    delay = Math.min(5000, delay * 2)
  }
  if (import.meta.env.VITE_LEGACY_WORKSPACE === '1') {
    createApp(mode === 'central' ? CentralApp : LocalApp).mount('#app')
  } else {
    const { default: RcApp } = await import('./app/RcApp.vue')
    createApp(RcApp, { mode }).mount('#app')
  }
}
