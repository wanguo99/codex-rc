import { onBeforeUnmount, ref } from 'vue'
import { currentScope, sessionKey, type SessionRef, type EnvironmentVersions } from '../domain/scope'

export function useSessionDrafts() {
  const drafts = ref<Record<string, string>>({}),
    images = ref<Record<string, string[]>>({})
  function draft(row: SessionRef | null) {
    return row ? (drafts.value[sessionKey(row.target, row.epoch, row.threadId)] ?? '') : ''
  }
  function attachments(row: SessionRef | null) {
    return row ? (images.value[sessionKey(row.target, row.epoch, row.threadId)] ?? []) : []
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
  function prune(versions: EnvironmentVersions, retainUnknown?: ReadonlySet<string>) {
    for (const map of [drafts.value, images.value])
      for (const key of Object.keys(map)) {
        const [target, epoch] = JSON.parse(key) as [string, string, string]
        if (!versions[target] && retainUnknown?.has(target)) continue
        if (!currentScope({ target, epoch }, versions)) delete map[key]
      }
  }
  function clear() {
    drafts.value = {}
    images.value = {}
  }
  onBeforeUnmount(clear)
  return { draft, attachments, updateDraft, updateImages, prune, clear }
}
