import { createApp } from 'vue'
import { DeploymentIncompatible, discoverDeployment } from './adapters/deployment'
import type { DeploymentMode } from './domain/scope'
import { isolatedAccountTab } from './tabSessions'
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
  // The public offline shell can install before the deployment API responds.
  // The Central page has its own PushManager subscription on a shared origin.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    const worker = location.pathname === '/central/' ? '/central/sw.js' : '/sw.js'
    void navigator.serviceWorker.register(worker).catch(() => {})
  }
  let delay = 500
  let mode: DeploymentMode
  let combined = false
  let sharedLogin = false
  // Do not fall back to local mode for a gateway failure. Wait for the
  // deployment marker, without requiring a page reload or credentials.
  for (;;) {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 12000)
    try {
      const deployment = await discoverDeployment(controller.signal)
      mode = deployment.mode
      combined = !!deployment.combined
      sharedLogin = !!deployment.sharedLogin
      break
    } catch (error) {
      reconnecting(error instanceof DeploymentIncompatible ? error.message : undefined)
    } finally {
      clearTimeout(timeout)
    }
    await new Promise<void>((resolve) => setTimeout(resolve, delay))
    delay = Math.min(5000, delay * 2)
  }
  if (combined && location.pathname === '/') {
    const query = new URLSearchParams(location.search)
    const hash = new URLSearchParams(location.hash.slice(1))
    if (isolatedAccountTab) {
      location.replace('/central/' + location.search + location.hash)
      return
    }
    if (query.get('mode') === 'local') mode = 'local'
    else if (hash.has('thread') && !hash.has('target')) {
      mode = 'local'
      history.replaceState(history.state, '', '/?mode=local' + location.hash)
    } else {
      location.replace('/central/' + location.hash)
      return
    }
  }
  if (mode === 'local' && isolatedAccountTab) {
    reconnecting('独立账号标签页仅支持 Central 模式，请通过正常入口打开 Local。')
    return
  }
  if (mode === 'local') {
    const { default: LocalWorkspace } = await import('./LocalWorkspace.vue')
    createApp(LocalWorkspace, { combined, sharedLogin }).mount('#app')
  } else {
    const { default: RcApp } = await import('./app/RcApp.vue')
    createApp(RcApp, { mode, combined, sharedLogin }).mount('#app')
  }
}
