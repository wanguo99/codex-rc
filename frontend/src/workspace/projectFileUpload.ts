import { onBeforeUnmount, ref, shallowRef, watch, type Ref } from 'vue'
import type { CommandPort } from '../adapters/ports'
import { sessionKey, type SessionRef } from '../domain/scope'
import { limits } from '../domain/composer'

export type ProjectDirectory = { cwd: string; version: string }
type UploadSelection = { scope: SessionRef; directory: ProjectDirectory }
type Overflow = { file: File; reason: string }[]
export function useProjectFileUpload(
  picker: Readonly<Ref<HTMLInputElement | null>>,
  selection: () => SessionRef | null,
  allowed: () => boolean,
  directory: () => ProjectDirectory | null,
  upload: CommandPort['uploadProjectFile'],
) {
  const options = ref(false)
  const fileName = ref('')
  const progress = ref<number | null>(null)
  const note = ref('')
  const error = ref(false)
  const offer = shallowRef<(UploadSelection & { items: Overflow }) | null>(null)
  let chosenFor: UploadSelection | null = null
  let active: AbortController | null = null
  const key = (scope: SessionRef | null) =>
    scope ? sessionKey(scope.target, scope.epoch, scope.threadId) : null

  function stop() {
    offer.value = null
    chosenFor = null
    active?.abort()
  }
  watch(
    () => key(selection()),
    () => {
      stop()
      active = null
      options.value = false
      progress.value = null
      note.value = ''
    },
    { flush: 'sync' },
  )
  watch(
    allowed,
    (ready) => {
      if (!ready) {
        options.value = false
        stop()
      }
    },
    { flush: 'sync' },
  )
  onBeforeUnmount(stop)

  function choose() {
    const scope = selection()
    const selectedDirectory = directory()
    if (!scope || !selectedDirectory || !allowed() || active) return
    chosenFor = { scope, directory: selectedDirectory }
    options.value = false
    picker.value?.click()
  }
  function selected(event: Event) {
    const input = event.currentTarget as HTMLInputElement
    const files = Array.from(input.files ?? [])
    input.value = ''
    const chosen = chosenFor
    chosenFor = null
    if (chosen) void send(chosen, files)
  }
  function confirm() {
    const pending = offer.value
    offer.value = null
    if (pending)
      void send(
        pending,
        pending.items.map((item) => item.file),
      )
  }
  async function send({ scope, directory: selectedDirectory }: UploadSelection, files: File[]) {
    if (!files.length || !allowed() || active || key(scope) !== key(selection())) return
    const invalid = files.find((file) => !file.size || file.size > limits.projectFileBytes)
    if (invalid) {
      error.value = true
      note.value = '文件为空或超过工程上传限制，未上传 · ' + invalid.name
      return
    }
    const controller = (active = new AbortController())
    error.value = false
    note.value = ''
    let done = 0
    try {
      for (const file of files) {
        if (
          controller.signal.aborted ||
          active !== controller ||
          !allowed() ||
          key(scope) !== key(selection())
        )
          return
        fileName.value = (files.length > 1 ? done + 1 + '/' + files.length + ' · ' : '') + file.name
        progress.value = 0
        const receipt = await upload(scope, file, selectedDirectory.version, controller.signal, (sent) => {
          if (active === controller) progress.value = Math.min(100, Math.round((sent / file.size) * 100))
        })
        if (active !== controller) return
        done++
        note.value =
          files.length === 1
            ? '已上传到工程目录 · ' + receipt.name
            : '已上传到工程目录 ' + done + '/' + files.length + ' · ' + receipt.name
      }
    } catch (e) {
      if (active === controller) {
        error.value = !controller.signal.aborted
        note.value =
          '已完成 ' +
          done +
          '/' +
          files.length +
          '，已停止 · ' +
          files[done].name +
          ' · ' +
          (controller.signal.aborted
            ? '已取消上传，如有需要请核对目标目录。'
            : e instanceof Error
              ? e.message
              : '上传未确认，请核对目标目录。')
      }
    } finally {
      if (active === controller) {
        active = null
        progress.value = null
      }
    }
  }

  return { options, fileName, progress, note, error, choose, selected, stop, offer, confirm }
}
