import { createApp } from 'vue'
import { DeploymentIncompatible, discoverDeployment, supportsAccountTabs } from './adapters/deployment'
import {
  finishLegacyAccountVisit,
  initializeFreshAccountSlot,
  isolatedAccountTab,
  needsFreshAccountSlot,
} from './tabSessions'
import { applyDocumentTheme } from './appearance'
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
  applyDocumentTheme('dark')
  const freshAccountVisit = needsFreshAccountSlot()
  // The public offline shell can install before the deployment API responds.
  // The Central page has its own PushManager subscription on a shared origin.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    const worker = location.pathname === '/central/' ? '/central/sw.js' : '/sw.js'
    void navigator.serviceWorker.register(worker).catch(() => {})
  }
  // Load the public shell while compatibility is checked, but never mount
  // it or start private reads until the account slot is resolved.
  const app = import('./app/RcApp.vue').then(
    (value) => ({ value }),
    (error: unknown) => ({ error }),
  )
  let delay = 500
  for (;;) {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 12000)
    try {
      const [, tabs] = await Promise.all([
        discoverDeployment(controller.signal),
        freshAccountVisit ? supportsAccountTabs(controller.signal) : Promise.resolve(false),
      ])
      if (freshAccountVisit) {
        if (tabs) initializeFreshAccountSlot()
        else if (isolatedAccountTab) throw new DeploymentIncompatible()
        else finishLegacyAccountVisit()
      }
      break
    } catch (error) {
      reconnecting(error instanceof DeploymentIncompatible ? error.message : undefined)
    } finally {
      controller.abort()
      clearTimeout(timeout)
    }
    await new Promise<void>((resolve) => setTimeout(resolve, delay))
    delay = Math.min(5000, delay * 2)
  }
  const loaded = await app
  if ('error' in loaded) throw loaded.error
  createApp(loaded.value.default).mount('#app')
}
