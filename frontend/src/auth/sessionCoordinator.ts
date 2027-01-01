import { readonly, shallowRef } from 'vue'
import type { AuthState, IdentityPort, LoginInput } from '../adapters/ports'
import type { IdentityContext } from '../domain/scope'

type Phase = 'restoring' | 'ready' | 'restricted' | 'signed-out' | 'degraded'
type Flight = { generation: number; controller: AbortController; result: Promise<AuthState | null> }

const sameBinding = (a: IdentityContext, b: IdentityContext) =>
  a.principalId === b.principalId && a.workspaceId === b.workspaceId && a.deviceId === b.deviceId

// A caller owns its wait, not the shared network read. Invalidation, rather
// than a cancelled view, owns cancellation of the generation's transport.
function waitFor<T>(result: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return result
  if (signal.aborted) return Promise.reject(signal.reason)
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason)
    signal.addEventListener('abort', abort, { once: true })
    result.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort))
  })
}

export function createSessionCoordinator(
  port: Pick<IdentityPort, 'identity' | 'login'>,
  bind: (device: string | null, invalidate?: boolean) => void,
  onInvalidate: () => void = () => {},
) {
  const state = shallowRef<AuthState | null>(null)
  const phase = shallowRef<Phase>('restoring')
  // A failed identity read requires an online or explicit retry. A transport
  // disruption alone still allows one shared recovery read from the workspace.
  const offlineCheck = shallowRef(false)
  let generation = 0
  let flight: Flight | null = null
  let expected: IdentityContext | null = null
  let disposed = false

  function invalidate(retain: IdentityContext | null = null) {
    generation++
    const old = flight
    flight = null
    expected = retain
    old?.controller.abort()
    bind(null, true)
    state.value = null
    offlineCheck.value = false
    phase.value = 'restoring'
    onInvalidate()
  }

  function publish(value: AuthState) {
    const identity = value.identity
    const current = state.value?.identity
    // Never accept a different cookie identity into a mounted workspace or
    // into its recovery path. An explicit login can establish another one.
    const replaced = !!expected && value.authenticated && (!identity || !sameBinding(expected, identity))
    if (
      replaced ||
      (expected && !identity) ||
      (current && !state.value?.mustChangePassword && value.mustChangePassword)
    )
      invalidate(replaced ? null : expected)
    if (replaced || !value.authenticated || !identity) {
      value = {
        ...value,
        authenticated: false,
        mustChangePassword: false,
        identity: null,
        account: undefined,
        promptLibraryAccess: false,
        manageThreads: false,
        deleteThreads: false,
      }
    }
    const accepted = value.identity
    const context = accepted ? (state.value?.identity ?? Object.freeze({ ...accepted, generation })) : null
    expected = context
    bind(context?.deviceId ?? null)
    state.value = Object.freeze({
      ...value,
      identity: context,
      account: value.account ? Object.freeze({ ...value.account }) : undefined,
    })
    phase.value = value.mustChangePassword ? 'restricted' : context ? 'ready' : 'signed-out'
    offlineCheck.value = false
    return state.value
  }

  function read(): Promise<AuthState | null> {
    if (disposed) return Promise.resolve(null)
    if (flight?.generation === generation) return flight.result
    const started = generation
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(12000)])
    const result = Promise.resolve().then(async () => {
      try {
        const value = await port.identity(signal)
        if (disposed || started !== generation || signal.aborted) return null
        return publish(value)
      } catch (error) {
        if (disposed || started !== generation) return null
        offlineCheck.value = !!state.value?.identity
        phase.value = 'degraded'
        throw error
      } finally {
        if (flight?.generation === started) flight = null
      }
    })
    flight = { generation: started, controller, result }
    return result
  }

  function restore(signal?: AbortSignal) {
    if (signal?.aborted) return Promise.reject(signal.reason)
    return waitFor(read(), signal)
  }

  // Local ownership only. Every private API still authenticates and authorizes
  // the actual request on the server.
  function isCurrent(identity: IdentityContext, signal?: AbortSignal) {
    const bound = state.value?.identity
    return (
      !disposed &&
      !signal?.aborted &&
      !!bound &&
      !state.value?.mustChangePassword &&
      identity.generation === generation &&
      sameBinding(bound, identity)
    )
  }

  function canWrite(identity: IdentityContext, signal?: AbortSignal) {
    return phase.value === 'ready' && isCurrent(identity, signal)
  }

  async function verifySensitive(identity: IdentityContext, signal: AbortSignal) {
    if (!isCurrent(identity, signal)) return false
    const value = await restore(signal)
    return !!value && isCurrent(identity, signal)
  }

  function revalidateRecovery(
    identity: IdentityContext,
    signal: AbortSignal,
    stage?: 'disconnected-environments',
  ) {
    if (offlineCheck.value || !isCurrent(identity, signal)) return Promise.resolve(false)
    // During a service stop, use the existing device-bound environment GET
    // to detect availability. Its result still needs the full check below
    // before publication. The phase remains degraded and writes stay blocked.
    if (stage === 'disconnected-environments') return Promise.resolve(true)
    // Only a meaningful transport disruption needs an independent identity
    // read. Stable business reads never poll /auth/session.
    return phase.value === 'degraded' ? verifySensitive(identity, signal) : Promise.resolve(true)
  }

  async function login(input: LoginInput) {
    const previous = state.value?.authenticated === false ? state.value : null
    invalidate()
    // Keep the anonymous form mounted while the browser waits for the login result.
    if (previous) state.value = previous
    const started = generation
    try {
      await port.login(input)
    } catch (error) {
      if (!disposed && generation === started && previous) publish(previous)
      throw error
    }
    if (!disposed && generation === started) {
      state.value = null
      await restore()
    }
  }

  function recover() {
    if (state.value?.authenticated) invalidate(state.value.identity)
    return restore()
  }

  return {
    state: readonly(state),
    phase: readonly(phase),
    offlineCheck: readonly(offlineCheck),
    restore,
    verifySensitive,
    isCurrent,
    canWrite,
    revalidateRecovery,
    login,
    recover,
    invalidate,
    degrade: () => {
      if (state.value?.authenticated) phase.value = 'degraded'
    },
    dispose: () => {
      disposed = true
      invalidate()
    },
  }
}
