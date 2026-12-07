import { createApp } from 'vue'
import { DeploymentIncompatible, discoverDeployment, supportsAccountTabs } from './adapters/deployment'
import type { DeploymentMode } from './domain/scope'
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
  applyDocumentTheme(window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
  const freshAccountVisit = needsFreshAccountSlot()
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
      const explicitSharedEntry =
        sharedLogin &&
        location.pathname === '/central/' &&
        !isolatedAccountTab &&
        new URLSearchParams(location.search).get('shared-login') === '1'
      if (explicitSharedEntry) {
        // A deliberate Local-to-Central transition in a legacy combined deployment
        // retains the linked owner's default login; a plain new tab does not.
        finishLegacyAccountVisit()
        const url = new URL(location.href)
        url.searchParams.delete('shared-login')
        history.replaceState(history.state, '', url)
      } else if (
        mode === 'central' &&
        (!combined || location.pathname === '/central/') &&
        freshAccountVisit
      ) {
        if (await supportsAccountTabs(controller.signal)) initializeFreshAccountSlot()
        else if (isolatedAccountTab) throw new DeploymentIncompatible()
        else finishLegacyAccountVisit()
      }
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
    if (freshAccountVisit) finishLegacyAccountVisit()
    const { default: LocalWorkspace } = await import('./LocalWorkspace.vue')
    createApp(LocalWorkspace, { combined, sharedLogin }).mount('#app')
  } else {
    const { default: RcApp } = await import('./app/RcApp.vue')
    createApp(RcApp, { mode, combined, sharedLogin }).mount('#app')
  }
}
