import { onScopeDispose, ref, shallowRef, watch, type Ref } from 'vue'
import type { ProjectDirectory, ProjectFilePort } from '../../ports/projectFiles'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import { limits } from '../../domain/composer'

type Overflow = { file: File; reason: string }[]
type Choice = { scope: SessionRef; directory: ProjectDirectory }

export function useProjectFileUpload(
  picker: Readonly<Ref<HTMLInputElement | null>>,
  selection: () => SessionRef | null,
  allowed: () => boolean,
  port: ProjectFilePort,
  directory: () => ProjectDirectory | undefined,
  checking: () => boolean,
) {
  const options = ref(false)
  const fileName = ref('')
  const progress = ref<number | null>(null)
  const note = ref('')
  const error = ref(false)
  const offer = shallowRef<(Choice & { items: Overflow; returnTo?: HTMLElement }) | null>(null)
  let chosenFor: Choice | null = null
  let active: AbortController | null = null
  const key = (scope: SessionRef | null) => scope && sessionRefKey(scope)

  function stop() {
    offer.value = null
    chosenFor = null
    active?.abort()
  }
  function clearProjectUpload() {
    stop()
    active = null
    options.value = false
    progress.value = null
    fileName.value = note.value = ''
    error.value = false
  }
  watch(() => key(selection()), clearProjectUpload, { flush: 'sync' })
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
  onScopeDispose(clearProjectUpload)

  // H086, operations and the directory settle together. The previously
  // displayed directory cannot authorize a file while that read is pending.
  function waitForControl(signal: AbortSignal) {
    return new Promise<void>((resolve) => {
      const unwatch = watch(
        checking,
        (reading) => {
          if (!reading) finish()
        },
        { flush: 'post' },
      )
      function finish() {
        unwatch()
        signal.removeEventListener('abort', finish)
        resolve()
      }
      signal.addEventListener('abort', finish)
    })
  }

  function choose() {
    if (!allowed() || active) return
    const scope = selection()
    const original = directory()
    if (!scope || !original) return
    chosenFor = { scope, directory: original }
    options.value = false
    picker.value?.click()
  }
  function selected(event: Event) {
    const input = event.currentTarget as HTMLInputElement
    const files = Array.from(input.files ?? [])
    input.value = ''
    const choice = chosenFor
    chosenFor = null
    if (choice) void send(choice, files)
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
  async function send({ scope, directory: original }: Choice, files: File[]) {
    if (!files.length || !allowed() || active || key(scope) !== key(selection())) return
    const invalid = files.find((file) => !file.size || file.size > limits.projectFileBytes)
    if (invalid) {
      error.value = true
      note.value = '文件为空或超过工程上传限制，未上传 · ' + invalid.name
      return
    }
    const controller = (active = new AbortController())
    const { signal } = controller
    error.value = false
    note.value = ''
    let done = 0
    try {
      for (const file of files) {
        fileName.value = (files.length > 1 ? done + 1 + '/' + files.length + ' · ' : '') + file.name
        progress.value = 0
        const changed = '工作目录已变化，请重新选择。'
        let verified = false
        if (!done) note.value = '正在核对工作目录…'
        for (;;) {
          signal.throwIfAborted()
          if (active !== controller || !allowed() || key(scope) !== key(selection())) return
          if (checking()) {
            await waitForControl(signal)
            continue
          }
          if (directory() !== original) throw new Error(changed)
          if (verified) break
          // H086 can veto a choice, never rebind it. Recheck the live view
          // after the read, then send only the original version for H101 to check.
          const read = AbortSignal.any([signal, AbortSignal.timeout(15000)])
          const current = await port.readProjectDirectory(scope, read)
          read.throwIfAborted()
          if (current?.cwd !== original.cwd || current.version !== original.version) throw new Error(changed)
          verified = true
        }
        if (!done) note.value = ''
        const receipt = await port.uploadProjectFile(scope, file, original.version, signal, (sent) => {
          if (active === controller && !signal.aborted)
            progress.value = Math.min(100, Math.round((sent / file.size) * 100))
        })
        if (active !== controller) return
        signal.throwIfAborted()
        done++
        const count = files.length > 1 ? ' ' + done + '/' + files.length : ''
        note.value = '已上传到工程目录' + count + ' · ' + receipt.name
      }
    } catch (e) {
      if (active === controller) {
        error.value = !signal.aborted
        note.value =
          '已完成 ' +
          done +
          '/' +
          files.length +
          '，已停止 · ' +
          files[done].name +
          ' · ' +
          (signal.aborted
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

  return {
    options,
    fileName,
    progress,
    note,
    error,
    choose,
    selected,
    stop,
    clearProjectUpload,
    offer,
    confirm,
  }
}
