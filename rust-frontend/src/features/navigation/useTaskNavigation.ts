import { computed, ref, watch, type Ref } from 'vue'
import type { TaskSection } from '../../domain/session'
import { sessionRefKey as rowKey, type SessionRef } from '../../domain/scope'
import { chatSwipe } from './touchNavigation'

type Signal<T> = Readonly<Ref<T>>
type Anchor = MouseEvent | HTMLElement | null

interface Options<Row extends SessionRef> {
  mobile: Signal<boolean>
  mobileChat: Signal<boolean>
  management: Signal<unknown>
  managedRow: Signal<Row | undefined>
  current: Signal<Row | undefined>
  canViewPlan: Signal<boolean>
  prefersPlan: () => boolean
  busy: () => boolean
  anchor: () => HTMLElement | null
  sameSelection: (row: Row) => boolean
  openManagement: (row: Row, event: Anchor) => void
  closeManagement: (restoreFocus?: boolean) => void
}

// Only the committed action may activate the task view. Preview uses the
// existing row and never invokes an adapter or changes the underlying menu.
export function useTaskNavigation<Row extends SessionRef>(options: Options<Row>) {
  const {
    mobile,
    mobileChat,
    management,
    managedRow,
    current,
    canViewPlan,
    sameSelection,
    openManagement,
    closeManagement,
  } = options
  const taskSection = ref<TaskSection>()
  const floatingPlan = computed(() => taskSection.value === 'plan')
  const swipePreview = ref(false)
  const swipePlan = computed(() => canViewPlan.value && options.prefersPlan())
  const menuRow = computed(() => managedRow.value ?? (swipePreview.value ? current.value : undefined))
  let directPlan = false

  function backFromTask() {
    if (directPlan) closeManagement()
    else taskSection.value = undefined
  }
  const closeSwipe = chatSwipe(
    () =>
      mobile.value &&
      mobileChat.value &&
      managedRow.value &&
      (!taskSection.value || taskSection.value === 'children') &&
      !options.busy()
        ? rowKey(managedRow.value)
        : undefined,
    () => closeManagement(),
  )

  function preview(open: boolean) {
    swipePreview.value = open && !floatingPlan.value
  }
  function chatForward() {
    const anchor = options.anchor()
    if (swipePlan.value) viewPlan(anchor)
    else if (current.value) openManagement(current.value, anchor)
  }
  watch(
    management,
    () => {
      directPlan = false
      taskSection.value = undefined
    },
    { flush: 'sync' },
  )
  watch(
    () =>
      floatingPlan.value &&
      (!canViewPlan.value ||
        !managedRow.value ||
        !sameSelection(managedRow.value) ||
        (mobile.value && !mobileChat.value)),
    (invalid) => {
      if (invalid) closeManagement(false)
    },
  )
  function viewPlan(event: Anchor) {
    if (!current.value || !canViewPlan.value || floatingPlan.value) return
    const previous = management.value
    openManagement(current.value, event)
    if (management.value && management.value !== previous) {
      directPlan = true
      taskSection.value = 'plan'
    }
  }

  return {
    taskSection,
    floatingPlan,
    swipePreview,
    swipePlan,
    menuRow,
    preview,
    backFromTask,
    closeSwipe,
    chatForward,
    viewPlan,
  }
}
