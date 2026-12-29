import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { IdentityContext } from '../../domain/scope'
import type { ConnectionPort, ConnectionStatus, ManagedTarget } from '../../ports/connections'

type DirectoryContext = {
  panel: 'targets' | 'users' | null
  admin: boolean
  identity: IdentityContext
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
}

export function useConnectionDirectory(
  port: ConnectionPort,
  props: DirectoryContext,
  notify: (event: 'expired' | 'changed') => void,
) {
  const targets = shallowRef<ManagedTarget[]>([])
  const error = ref('')
  const loading = ref(false)
  const detailTarget = ref<string | null>(null)
  const enrolling = ref(false)
  const panelBlocked = computed(() => enrolling.value || detailTarget.value !== null)
  let read: AbortController | undefined

  function fail(cause: unknown) {
    const failure = port.failure(cause)
    if (failure.expired) notify('expired')
    else error.value = failure.message
  }

  async function refresh() {
    read?.abort()
    error.value = ''
    if (props.panel !== 'targets') {
      loading.value = false
      return
    }
    const controller = (read = new AbortController())
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
    const identity = props.identity
    const current = () => props.identityCurrent(identity, signal) && props.panel === 'targets'
    loading.value = true
    try {
      if (!current()) return
      const items = await port.list(signal)
      if (current()) targets.value = items
    } catch (cause) {
      if (current()) {
        if (port.failure(cause).inaccessible) targets.value = []
        fail(cause)
      }
    } finally {
      if (read === controller) loading.value = false
    }
  }

  function changed() {
    void refresh()
    notify('changed')
  }
  function publish(value: ConnectionStatus) {
    targets.value = targets.value.map((target) =>
      target.id === value.targetId
        ? { ...target, connectionState: value.state, lastVerifiedAt: value.lastVerifiedAt }
        : target,
    )
    changed()
  }
  function report(cause: unknown) {
    if (port.failure(cause).missing) changed()
    else fail(cause)
  }
  watch(
    () => [props.panel, props.admin, props.identity.generation],
    () => {
      targets.value = []
      detailTarget.value = null
      enrolling.value = false
      void refresh()
    },
    { immediate: true },
  )
  onBeforeUnmount(() => read?.abort())
  return { targets, panelBlocked, detailTarget, enrolling, error, loading, refresh, changed, publish, report }
}
