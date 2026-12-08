import { onBeforeUnmount, ref } from 'vue'
import { currentScope, sessionKey, type SessionRef, type EnvironmentVersions } from '../domain/scope'
import type { FileAttachment } from '../domain/fileAttachments'

export function useSessionDrafts() {
  const drafts = ref<Record<string, string>>({}),
    images = ref<Record<string, string[]>>({}),
    files = ref<Record<string, FileAttachment[]>>({})
  function draft(row: SessionRef | null) {
    return row ? (drafts.value[sessionKey(row.target, row.epoch, row.threadId)] ?? '') : ''
  }
  function attachments(row: SessionRef | null) {
    return row ? (images.value[sessionKey(row.target, row.epoch, row.threadId)] ?? []) : []
  }
  function fileAttachments(row: SessionRef | null) {
    return row ? (files.value[sessionKey(row.target, row.epoch, row.threadId)] ?? []) : []
  }
  function updateDraft(target: string, epoch: string, thread: string, value: string) {
    const key = sessionKey(target, epoch, thread)
    if (value) drafts.value[key] = value
    else delete drafts.value[key]
  }
  function updateImages(target: string, epoch: string, thread: string, value: string[]) {
    const key = sessionKey(target, epoch, thread)
    if (value.length) images.value[key] = [...value]
    else delete images.value[key]
  }
  function updateFiles(target: string, epoch: string, thread: string, value: FileAttachment[]) {
    const key = sessionKey(target, epoch, thread)
    if (value.length) files.value[key] = [...value]
    else delete files.value[key]
  }
  function prune(versions: EnvironmentVersions, retainUnknown?: ReadonlySet<string>) {
    for (const map of [drafts.value, images.value, files.value])
      for (const key of Object.keys(map)) {
        const [target, epoch] = JSON.parse(key) as [string, string, string]
        if (!versions[target] && retainUnknown?.has(target)) continue
        if (!currentScope({ target, epoch }, versions)) delete map[key]
      }
  }
  function clear() {
    drafts.value = {}
    images.value = {}
    files.value = {}
  }
  onBeforeUnmount(clear)
  return { draft, attachments, fileAttachments, updateDraft, updateImages, updateFiles, prune, clear }
}
