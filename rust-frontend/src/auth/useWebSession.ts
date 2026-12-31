import { nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useLogout } from './useLogout'
import type { IdentityPort } from '../ports/identity'
import { watchLoginChange, notifyLoginChange, rememberDevice, replacedEvent } from '../browserLogin'
import { createSessionCoordinator } from './sessionCoordinator'
import { resetDocumentTheme } from '../shared/browser/documentTheme'

type ScopeHooks = {
  clearScope(): void
  clearNavigation(): void
}

export function useWebSession(port: IdentityPort, hooks: ScopeHooks) {
  const authSession = createSessionCoordinator(port, port.bindSessionDevice, clearScope)
  const auth = authSession.state
  // Network events can arrive repeatedly while the same identity check is failing.
  let retriedOnline = false
  // Keep the login and workspace URLs in the same entry scope. Replacing the
  // history entry preserves session anchors without leaving a stale login page.
  watch(auth, (state) => {
    if (!state) return
    retriedOnline = false
    const url = new URL(location.href)
    const path = state.authenticated ? '/' : '/login'
    if (url.pathname === path) return
    url.pathname = path
    history.replaceState(history.state, '', url)
  })
  port.bindMutationReadiness(() => !!auth.value?.identity && authSession.canWrite(auth.value.identity))
  const busy = ref(false)
  const error = ref('')
  const username = ref('')
  const password = ref('')
  const passwordVisible = ref(false)
  const passwordField = useTemplateRef<HTMLInputElement>('passwordField')
  watch(passwordField, (field) => {
    if (!field) {
      password.value = ''
      passwordVisible.value = false
    }
  })
  function togglePassword() {
    syncCredentials()
    passwordVisible.value = !passwordVisible.value
  }
  function syncCredentials() {
    // Autofill can update DOM values without firing input events.
    if (nameField.value) username.value = nameField.value.value
    if (passwordField.value) password.value = passwordField.value.value
  }
  const keepLogin = ref(false)
  const offlineCheck = ref(false)
  const nameField = ref<HTMLInputElement>()
  const lifetime = new AbortController()
  const replaced = ref(false)
  function lockPage() {
    authSession.invalidate()
    replaced.value = true
    resetDocumentTheme()
  }
  function enterCurrent() {
    rememberDevice(null)
    location.reload()
  }
  function cover(hidden: boolean) {
    const root = document.getElementById('app')
    if (root) {
      root.inert = hidden
      root.style.visibility = hidden ? 'hidden' : ''
    }
  }
  let verification = 0
  function clearScope() {
    verification++
    offlineCheck.value = false
    cover(false)
    hooks.clearScope()
    port.resetReadConnection()
  }
  async function recheck(cross = false) {
    if (logoutPending.value || replaced.value) return
    const previous = auth.value?.identity
    if (!previous) return
    if (cross) authSession.invalidate(previous)
    const attempt = ++verification
    cover(true)
    try {
      await authSession.restore(lifetime.signal)
      if (attempt === verification) offlineCheck.value = false
    } catch {
      if (attempt !== verification) return
      // A failed transport says nothing about the cookie. Keep private UI covered until verified.
      offlineCheck.value = !!auth.value?.identity
      if (!offlineCheck.value) error.value = '暂时无法核验登录'
    } finally {
      if (attempt === verification) cover(offlineCheck.value)
    }
  }
  async function readIdentity() {
    const state = await authSession.restore(lifetime.signal)
    if (state && (!state.identity || state.mustChangePassword)) {
      hooks.clearNavigation()
    }
  }
  async function runAuth(action: () => Promise<void>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try {
      await action()
    } catch (e) {
      if (!lifetime.signal.aborted) error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }
  const loadIdentity = () => runAuth(readIdentity)
  async function login(event?: SubmitEvent) {
    if (busy.value) return
    const form = event?.currentTarget
    // Password managers and browser form restoration can change live DOM fields
    // without dispatching input events. Submit the displayed values, never stale refs.
    if (!(form instanceof HTMLFormElement)) return
    const fields = new FormData(form)
    const name = String(fields.get('username') ?? '').trim()
    const value = String(fields.get('password') ?? '')
    username.value = name
    password.value = value
    passwordVisible.value = false
    resetDocumentTheme()
    await runAuth(async () => {
      const remember = !!auth.value?.rememberDays && keepLogin.value
      await authSession.login({
        username: name,
        password: value,
        remember,
      })
      if (!auth.value?.mustChangePassword) keepLogin.value = false
    })
  }
  const {
    pending: logoutPending,
    phase: logoutPhase,
    busy: logoutBusy,
    begin: beginLogout,
    retry,
    check,
    acceptNewIdentity,
  } = useLogout(
    port.logout,
    () => {
      authSession.invalidate()
      notifyLoginChange()
    },
    (changed) => {
      if (changed) rememberDevice(null)
      notifyLoginChange()
      void loadIdentity()
    },
  )
  watch(
    [authSession.phase, logoutPending],
    ([phase, pending]) => {
      if (pending || phase === 'signed-out' || phase === 'restricted') resetDocumentTheme()
    },
    { immediate: true, flush: 'sync' },
  )

  function logout() {
    const device = auth.value?.identity?.deviceId
    if (device && !busy.value) beginLogout(device)
  }
  async function passwordChanged() {
    keepLogin.value = false
    rememberDevice(null)
    notifyLoginChange()
    authSession.invalidate()
    await nextTick()
    await loadIdentity()
  }
  function expired() {
    if (!auth.value?.authenticated) return
    void authSession.recover().catch((e) => {
      if (!lifetime.signal.aborted) error.value = (e as Error).message
    })
  }

  onMounted(() => {
    const opts = { signal: lifetime.signal }
    window.addEventListener(replacedEvent, lockPage, opts)
    watchLoginChange(() => void recheck(true), lifetime.signal)
    window.addEventListener(
      'pagehide',
      (e) => {
        if (e.persisted && auth.value?.identity) cover(true)
      },
      opts,
    )
    window.addEventListener(
      'pageshow',
      (e) => {
        if (e.persisted) void recheck()
      },
      opts,
    )
    document.addEventListener(
      'visibilitychange',
      () => {
        if (document.visibilityState === 'visible') void recheck()
      },
      opts,
    )
    window.addEventListener(
      'offline',
      () => {
        // A verified workspace may need a fresh reconnect after a second outage.
        if (auth.value?.identity) retriedOnline = false
      },
      opts,
    )
    window.addEventListener(
      'online',
      () => {
        if (retriedOnline || busy.value || logoutPending.value || replaced.value) return
        if (!offlineCheck.value && auth.value) return
        retriedOnline = true
        if (offlineCheck.value) void recheck()
        else void loadIdentity()
      },
      opts,
    )
    window.addEventListener(port.expiredEvent, expired, opts)
  })
  onBeforeUnmount(() => {
    lifetime.abort()
    authSession.dispose()
    port.bindMutationReadiness(null)
  })
  return {
    signal: lifetime.signal,
    authSession,
    auth,
    busy,
    error,
    username,
    password,
    passwordVisible,
    expired,
    syncCredentials,
    togglePassword,
    keepLogin,
    offlineCheck,
    nameField,
    replaced,
    enterCurrent,
    recheck,
    loadIdentity,
    login,
    logoutPending,
    logoutPhase,
    logoutBusy,
    retry,
    check,
    acceptNewIdentity,
    logout,
    passwordChanged,
  }
}
