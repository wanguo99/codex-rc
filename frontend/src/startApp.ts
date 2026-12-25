import { configureLimits } from './domain/composer'
import { createApp } from 'vue'
import { updateStartupMessage } from './startupShell'
import { DeploymentIncompatible, discoverDeployment, supportsSharedLogin } from './adapters/deployment'
import './style.css'
import './theme.css'
import './workspace-ui.css'

export async function start() {
  const url = new URL(location.href)
  if (url.searchParams.has('account-slot')) {
    url.searchParams.delete('account-slot')
    const state = { ...history.state }
    delete state.codexRcAccountSlot
    history.replaceState(state, '', url)
  }
  // The public offline shell can install before the deployment API responds.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    const worker = location.pathname.startsWith('/central/') ? '/central/sw.js' : '/sw.js'
    void navigator.serviceWorker.register(worker).catch(() => {})
  }
  // Load the public shell while compatibility is checked, but never mount
  // it or start private reads until shared authentication is verified.
  const app = import('./app/RcApp.vue').then(
    (value) => ({ value }),
    (error: unknown) => ({ error }),
  )
  let delay = 500
  for (;;) {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 12000)
    try {
      const [deployment, shared] = await Promise.all([
        discoverDeployment(controller.signal),
        supportsSharedLogin(controller.signal),
      ])
      configureLimits(deployment.messageLimits)
      if (!shared) throw new DeploymentIncompatible()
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
