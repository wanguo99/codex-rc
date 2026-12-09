import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import type { CommandPort } from '../adapters/ports'
import { sessionKey, type SessionRef } from '../domain/scope'

const maxBytes = 1024 * 1024 * 1024

export function useProjectFileUpload(
  picker: Readonly<Ref<HTMLInputElement | null>>,
  selection: () => SessionRef | null,
  allowed: () => boolean,
  upload: CommandPort['uploadProjectFile'],
) {
  const options = ref(false)
  const fileName = ref('')
  const progress = ref<number | null>(null)
  const note = ref('')
  const error = ref(false)
  let chosenFor: SessionRef | null = null
  let active: AbortController | null = null
  const key = (scope: SessionRef | null) =>
    scope ? sessionKey(scope.target, scope.epoch, scope.threadId) : null

  function stop() {
    active?.abort()
  }

  watch(
    () => key(selection()),
    () => {
      stop()
      active = null
      chosenFor = null
      options.value = false
      progress.value = null
      note.value = ''
    },
    { flush: 'sync' },
  )
  watch(allowed, (ready) => {
    if (!ready) {
      options.value = false
      stop()
    }
  })
  onBeforeUnmount(stop)

  function choose() {
    if (!allowed() || active) return
    chosenFor = selection()
    options.value = false
    picker.value?.click()
  }

  async function selected(event: Event) {
    const input = event.currentTarget as HTMLInputElement
    const file = input.files?.[0]
    input.value = ''
    const scope = chosenFor
    chosenFor = null
    if (!file || !scope || !allowed() || active || key(scope) !== key(selection())) return
    if (file.size < 1 || file.size > maxBytes) {
      error.value = true
      note.value = '请选择非空且不超过 1 GiB 的文件。'
      return
    }
    const controller = (active = new AbortController())
    fileName.value = file.name
    progress.value = 0
    error.value = false
    note.value = ''
    try {
      const receipt = await upload(scope, file, controller.signal, (sent) => {
        if (active === controller) progress.value = Math.min(100, Math.round((sent / file.size) * 100))
      })
      if (active === controller) note.value = `已上传到工程目录 · ${receipt.name}`
    } catch (e) {
      if (active === controller) {
        error.value = !controller.signal.aborted
        note.value = controller.signal.aborted
          ? '已取消上传，如有需要请核对目标目录。'
          : e instanceof Error
            ? e.message
            : '上传未确认，请核对目标目录。'
      }
    } finally {
      if (active === controller) {
        active = null
        progress.value = null
      }
    }
  }

  return { options, fileName, progress, note, error, choose, selected, stop }
}
