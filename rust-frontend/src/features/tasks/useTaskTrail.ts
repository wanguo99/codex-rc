import { computed, nextTick, useTemplateRef, shallowReactive, watch, type Ref } from 'vue'
import type { PlanProposal, TaskSection, ThreadSummary } from '../../domain/session'
import { chatSwipe } from '../navigation'

interface Options {
  blocked: (swiping?: boolean) => boolean
  enter: (proposal?: PlanProposal) => void
  read: () => Promise<void>
}
export function useTaskTrail(
  props: { thread: ThreadSummary; back?: () => void },
  section: Ref<TaskSection>,
  options: Options,
) {
  const heading = useTemplateRef<HTMLElement>('heading')
  const body = useTemplateRef<HTMLElement>('body')
  // This history lives only while this session's panel is open. Keep geometry,
  // not a copy of a proposal or a goal that could have changed on another device.
  const trail = shallowReactive<('plan' | 'goal')[]>([])
  const parentTask = computed(() => {
    // A saved plan remains readable if a peer released the thread, but a goal needs a live subscription.
    const parent = trail.at(-1)
    return parent === 'goal' && !props.thread.attached ? undefined : parent
  })
  const scroll = new Map<TaskSection, number>()
  const swipe = chatSwipe(
    () => (props.back && section.value !== 'children' && !options.blocked(true) ? section.value : undefined),
    () => {
      if (parentTask.value) navigate(parentTask.value)
      else props.back?.()
    },
    'task',
  )
  function navigate(next: 'plan' | 'goal', proposal?: PlanProposal) {
    if (options.blocked() || (next === 'goal' && !props.thread.attached)) return
    if (proposal && (proposal.truncated || !proposal.revision || !proposal.text.trim())) return
    if (section.value === 'children') return
    scroll.set(section.value, body.value?.scrollTop ?? 0)
    if (!proposal && next === trail.at(-1)) trail.pop()
    else trail.push(section.value)
    options.enter(proposal)
    section.value = next
  }
  watch(section, async (next, _, cleanup) => {
    let current = true
    cleanup(() => (current = false))
    const loading = options.read()
    await nextTick()
    if (current) heading.value?.focus({ preventScroll: true })
    await loading
    await nextTick()
    if (current && section.value === next) body.value?.scrollTo(0, scroll.get(next) ?? 0)
  })

  return { body, parentTask, swipe, navigate }
}
