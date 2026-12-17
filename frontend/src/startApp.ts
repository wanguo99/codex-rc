import { configureLimits } from './domain/composer'
import { createApp } from 'vue'
import { updateStartupMessage } from './startupShell'
import { DeploymentIncompatible, discoverDeployment, supportsAccountTabs } from './adapters/deployment'
import {
  finishLegacyAccountVisit,
  initializeFreshAccountSlot,
  isolatedAccountTab,
  needsFreshAccountSlot,
} from './tabSessions'
import './style.css'
import './theme.css'
import './workspace-ui.css'

export async function start() {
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
      const [deployment, tabs] = await Promise.all([
        discoverDeployment(controller.signal),
        freshAccountVisit ? supportsAccountTabs(controller.signal) : Promise.resolve(false),
      ])
      configureLimits(deployment.messageLimits)
      if (freshAccountVisit) {
        if (tabs) initializeFreshAccountSlot()
        else if (isolatedAccountTab) throw new DeploymentIncompatible()
        else finishLegacyAccountVisit()
      }
      break
    } catch (error) {
      updateStartupMessage(
        error instanceof DeploymentIncompatible ? error.message : '暂时无法连接 Codex RC，正在自动重连…',
      )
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
