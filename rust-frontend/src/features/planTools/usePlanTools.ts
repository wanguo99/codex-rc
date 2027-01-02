import { computed, inject, onBeforeUnmount } from 'vue'
import { planToolsKey, type PlanToolsPort } from '../../ports/planTools'
import { scopeKey, type EnvironmentScope } from '../../domain/scope'

export function usePlanTools(props: { scope: EnvironmentScope }) {
  const service = inject<PlanToolsPort | null>(planToolsKey, null)
  const lifetime = new AbortController()
  onBeforeUnmount(() => lifetime.abort())
  // Only expose settings for the connection to which this panel was bound.
  const original = scopeKey(props.scope)
  const current = computed(() => scopeKey(props.scope) === original)
  return { service, lifetime, current }
}
