import { computed, ref, watch, type Ref } from 'vue'
import type { useCommands } from '../../application/commands'
import type { SessionRef } from '../../domain/scope'
import { interruptShortcut } from './interruptShortcut'

// A confirmation belongs to this visible selection and this turn. The
// command service still re-reads the authority immediately before dispatch.
export function useInterrupt(
  {
    control,
    canInterrupt,
    submit,
  }: Pick<ReturnType<typeof useCommands>, 'control' | 'canInterrupt' | 'submit'>,
  current: () => SessionRef | null,
  messageSearchOpen: Readonly<Ref<boolean>>,
  fullscreen: Readonly<Ref<boolean>>,
  exitFullscreen: () => void,
) {
  const interruptPrompt = ref<{
    scope: SessionRef
    turnId: string
    title: string
    returnTo: HTMLElement | null
  } | null>(null)
  const interruptCurrent = computed(() => {
    const prompt = interruptPrompt.value
    return (
      !!prompt &&
      canInterrupt.value &&
      current() === prompt.scope &&
      control.value?.thread.activeTurnId === prompt.turnId
    )
  })
  function stopShortcut(event: KeyboardEvent) {
    if (
      messageSearchOpen.value ||
      (!fullscreen.value && !canInterrupt.value) ||
      !interruptShortcut(event, '.chat')
    )
      return
    event.preventDefault()
    if (fullscreen.value) return exitFullscreen()
    openInterrupt()
  }
  function openInterrupt(event?: MouseEvent) {
    const scope = current()
    const thread = control.value?.thread
    if (!scope || !thread?.activeTurnId || !canInterrupt.value || interruptPrompt.value) return
    const origin = event?.currentTarget ?? document.activeElement
    interruptPrompt.value = {
      scope,
      turnId: thread.activeTurnId,
      title: thread.title,
      returnTo: origin instanceof HTMLElement ? origin : null,
    }
  }
  function closeInterrupt() {
    interruptPrompt.value = null
  }
  function confirmInterrupt() {
    const turn = interruptCurrent.value ? interruptPrompt.value?.turnId : undefined
    closeInterrupt()
    if (turn) void submit({ kind: 'interrupt', expectedTurnId: turn })
  }
  watch(interruptCurrent, (valid) => {
    if (!valid) closeInterrupt()
  })

  return { interruptPrompt, stopShortcut, openInterrupt, closeInterrupt, confirmInterrupt }
}
