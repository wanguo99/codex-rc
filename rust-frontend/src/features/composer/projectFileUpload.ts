import { onScopeDispose, ref, shallowRef, watch, type Ref } from 'vue'
import type { ProjectFilePort } from '../../ports/projectFiles'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import { limits } from '../../domain/composer'

type Overflow = { file: File; reason: string }[]
export function useProjectFileUpload(
  picker: Readonly<Ref<HTMLInputElement | null>>,
  selection: () => SessionRef | null,
  allowed: () => boolean,
  upload: ProjectFilePort['uploadProjectFile'],
  directory?: () => string | undefined,
  checking?: () => boolean,
  readDirectory?: ProjectFilePort['readProjectDirectory'],
) {
  const options = ref(false)
  const fileName = ref('')
  const progress = ref<number | null>(null)
  const note = ref('')
  const error = ref(false)
  const offer = shallowRef<{
    scope: SessionRef
    items: Overflow
    cwd: string
    returnTo?: HTMLElement
  } | null>(null)
  let chosenFor: { scope: SessionRef; cwd?: string } | null = null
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
  function waitForControl(pending: () => boolean, signal: AbortSignal) {
    return new Promise<void>((resolve) => {
      const unwatch = watch(
        pending,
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
    const cwd = directory?.()
    if (!scope || (directory && !cwd)) return
    chosenFor = { scope, cwd }
    options.value = false
    picker.value?.click()
  }
  function selected(event: Event) {
    const input = event.currentTarget as HTMLInputElement
    const files = Array.from(input.files ?? [])
    input.value = ''
    const choice = chosenFor
    chosenFor = null
    if (choice) void send(choice.scope, files, choice.cwd)
  }
  function confirm(cwd: string | undefined) {
    const pending = offer.value
    offer.value = null
    if (pending && pending.cwd === cwd)
      void send(
        pending.scope,
        pending.items.map((item) => item.file),
        pending.cwd,
      )
  }
  async function send(scope: SessionRef, files: File[], cwd?: string) {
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
        fileName.value = (files.length > 1 ? done + 1 + '/' + files.length + ' · ' : '') + file.name
        progress.value = 0
        const changed = '工作目录已变化，请重新选择。'
        let verify = readDirectory
        if (!done) note.value = '正在核对工作目录…'
        for (;;) {
          controller.signal.throwIfAborted()
          if (active !== controller || !allowed() || key(scope) !== key(selection())) return
          if (checking?.()) {
            await waitForControl(checking, controller.signal)
            continue
          }
          if (directory && (!cwd || directory() !== cwd)) throw new Error(changed)
          if (!verify) break
          // H101 resolves the directory on the server. Re-read H086 for
          // each original even if no directory notification has arrived.
          const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
          const current = await verify(scope, signal)
          signal.throwIfAborted()
          if (current !== cwd) throw new Error(changed)
          verify = undefined
        }
        if (!done) note.value = ''
        const receipt = await upload(scope, file, controller.signal, (sent) => {
          if (active === controller && !controller.signal.aborted)
            progress.value = Math.min(100, Math.round((sent / file.size) * 100))
        })
        if (active !== controller) return
        controller.signal.throwIfAborted()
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
