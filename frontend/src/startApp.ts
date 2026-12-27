import { configureLimits } from './domain/composer'
import { createApp } from 'vue'
import { updateStartupMessage } from './startupShell'
import { DeploymentIncompatible, probeDeployment } from './adapters/deployment'
import { createStartup } from './application/runtime/startup'
import type { Deployment } from './ports/deployment'
import { terminalEnabled } from './shared/browser/deployment'
import './style.css'
import './shared/styles/theme.css'
import './workspace-ui.css'

async function prepare() {
  const url = new URL(location.href)
  if (url.searchParams.has('account-slot')) {
    url.searchParams.delete('account-slot')
    const state = { ...history.state }
    delete state.codexRcAccountSlot
    history.replaceState(state, '', url)
  }
  // The public offline shell can install before the deployment API responds.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    void navigator.serviceWorker.register('/sw.js').catch(() => {})
  }
  // Load the public shell while compatibility is checked, but never mount
  // it or start private reads until shared authentication is verified.
  const { default: App } = await import('./app/RcApp.vue')
  return (deployment: Deployment) => {
    configureLimits(deployment.messageLimits)
    createApp(App).provide(terminalEnabled, deployment.sshTerminal).mount('#app')
  }
}

export const start = createStartup({
  probe: probeDeployment,
  prepare,
  unavailable: (error) =>
    updateStartupMessage(
      error instanceof DeploymentIncompatible ? error.message : '暂时无法连接 Codex RC，正在自动重连…',
    ),
})
