import { computed, onScopeDispose, ref, useTemplateRef, watch, type Ref } from 'vue'
import { sessionRefKey as rowKey, type SessionRef } from '../../domain/scope'
import type { ProjectDirectory, ProjectFilePort } from '../../ports/projectFiles'
import { loadAttachmentPreview } from '../../shared/ui/attachmentViewer'
import type { useSessionDrafts } from './draftsStore'
import { useProjectFileUpload } from './projectFileUpload'

type AttachmentChoice = { scope: SessionRef; replace: number | null; original?: ProjectDirectory }

export function useAttachments(
  drafts: ReturnType<typeof useSessionDrafts>,
  port: ProjectFilePort,
  selected: Readonly<Ref<SessionRef | null>>,
  archived: Readonly<Ref<boolean>>,
  {
    canSend,
    busy: commandBusy,
    checking,
  }: {
    canSend: Readonly<Ref<boolean>>
    busy: Readonly<Ref<boolean>>
    checking: Readonly<Ref<boolean>>
  },
  projectUploadReady: Readonly<Ref<boolean>>,
  sameSelection: (scope: SessionRef) => boolean,
  directory: () => ProjectDirectory | undefined,
) {
  const projectFilePicker = useTemplateRef<HTMLInputElement>('projectFilePicker')
  const project = useProjectFileUpload(
    projectFilePicker,
    () => selected.value,
    () => projectUploadReady.value,
    port,
    directory,
    () => checking.value || commandBusy.value,
  )

  const cancelOffer = useTemplateRef<HTMLButtonElement>('cancelOffer')
  const confirmOffer = useTemplateRef<HTMLButtonElement>('confirmOffer')
  const offerDisabled = computed(() => {
    const offer = project.offer.value
    return !!offer && offer.directory !== directory()
  })
  watch(offerDisabled, (disabled) => {
    // Keep Tab inside the dialog before the browser blurs its disabled button.
    if (disabled && document.activeElement === confirmOffer.value)
      cancelOffer.value?.focus({ preventScroll: true })
  })

  // Control may recover while the same account's saved input is still hidden.
  // Never merge a new pick into that temporarily empty view of the draft.
  const canAttach = computed(() => !!selected.value && canSend.value && !drafts.hiddenInput(selected.value))
  const picker = useTemplateRef<HTMLInputElement>('picker')
  let picking: AttachmentChoice | null = null
  const attachmentReading = ref(false)
  const fileError = ref('')
  // A native picker may report its choice after the next session has
  // already opened another picker. Give each generation its own DOM nodes.
  const pickerGeneration = ref(0)
  let releaseFrame: (() => void) | undefined

  // A file read can finish while WebKit is delivering a transcript resize.
  // Replacing the loading row with an error, preview or offer in that same
  // delivery resizes the transcript again before the browser can paint.
  function nextAttachmentFrame() {
    if (document.hidden) return
    return new Promise<void>((resolve) => {
      const frame = requestAnimationFrame(finish)
      function finish() {
        cancelAnimationFrame(frame)
        document.removeEventListener('visibilitychange', finish)
        releaseFrame = undefined
        resolve()
      }
      releaseFrame = finish
      document.addEventListener('visibilitychange', finish)
    })
  }
  function invalidateAttachmentReads() {
    pickerGeneration.value++
    releaseFrame?.()
    attachmentReading.value = false
    picking = null
    fileError.value = ''
  }
  onScopeDispose(invalidateAttachmentReads)
  watch([() => selected.value && rowKey(selected.value), archived], invalidateAttachmentReads, {
    flush: 'sync',
  })
  function chooseAttachment(replace: number | null = null) {
    if (!selected.value || attachmentReading.value || !canAttach.value) return
    picking = { scope: selected.value, replace, original: directory() }
    if (picker.value) {
      picker.value.multiple = replace === null
      picker.value.accept = replace === null ? '' : 'image/png,image/jpeg,image/webp'
      picker.value.click()
    }
  }
  function removeAttachment(index: number, image: boolean) {
    const scope = selected.value
    if (!scope || commandBusy.value || attachmentReading.value || drafts.hiddenInput(scope)) return
    fileError.value = ''
    drafts.removeAttachment(scope, index, image)
  }

  async function attach(picked: Blob[], { scope, replace, original }: AttachmentChoice) {
    if (
      !picked.length ||
      !sameSelection(scope) ||
      attachmentReading.value ||
      commandBusy.value ||
      !canAttach.value ||
      project.offer.value
    )
      return
    const generation = pickerGeneration.value
    const valid = () => generation === pickerGeneration.value && sameSelection(scope) && canAttach.value
    // The busy state can blur the launcher before the offer mounts.
    const launcher = document.activeElement
    attachmentReading.value = true
    fileError.value = ''
    try {
      const { prepareAttachments } = await import('./prepareAttachments')
      const nextImages = [...drafts.attachments(scope)]
      const nextFiles = [...drafts.fileAttachments(scope)]
      const { overflow, error } = await prepareAttachments(picked, nextImages, nextFiles, replace, valid)
      // Keep the editor stable while the first preview and its styles load.
      // Never release a send or apply a selection that changed while waiting.
      if ((nextImages.length || nextFiles.length) && valid()) await loadAttachmentPreview()
      if (valid()) await nextAttachmentFrame()
      if (!valid()) return
      drafts.updateAttachments(scope, nextImages, nextFiles)
      fileError.value = error
      if (overflow.length) {
        if (original && projectUploadReady.value && project.progress.value === null) {
          // A later focus choice takes priority over the original launcher.
          const returnTo =
            document.activeElement === document.body && launcher instanceof HTMLElement ? launcher : undefined
          project.offer.value = { scope, items: overflow, directory: original, returnTo }
        } else fileError.value = overflow[0].reason + '，暂时无法上传到工程目录。'
      }
    } catch {
      if (valid()) await nextAttachmentFrame()
      if (valid()) fileError.value = '附件读取失败，请重新选择。'
    } finally {
      if (generation === pickerGeneration.value) attachmentReading.value = false
    }
  }
  function addAttachments(event: Event) {
    const input = event.currentTarget as HTMLInputElement
    if (input !== picker.value) return
    const picked = [...(input.files ?? [])]
    input.value = ''
    const choice = picking
    picking = null
    if (choice) void attach(picked, choice)
  }
  const pasteFiles = computed(() => {
    const scope = selected.value
    const original = directory()
    return (files: Blob[]) => {
      if (scope) void attach(files, { scope, replace: null, original })
    }
  })

  return {
    ...project,
    offerDisabled,
    canAttach,
    pickerGeneration,
    selected(event: Event) {
      if (event.currentTarget === projectFilePicker.value) project.selected(event)
    },
    attachmentReading,
    fileError,
    invalidateAttachmentReads,
    chooseAttachment,
    removeAttachment,
    addAttachments,
    get pasteFiles() {
      return pasteFiles.value
    },
  }
}
