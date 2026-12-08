import { onBeforeUnmount, ref } from 'vue'
import {
  currentScope,
  sessionKey,
  type SessionRef,
  type EnvironmentScope,
  type EnvironmentVersions,
} from '../domain/scope'
import type { FileAttachment } from '../domain/fileAttachments'

type TextDraft = { text: string; account: string | null }
type Recovery = { text: string; account: string; originEpoch: string }
const recoveryKey = (target: string, thread: string) => JSON.stringify([target, thread])

export function useSessionDrafts(accountScope: (scope: EnvironmentScope) => string | null) {
  const drafts = ref<Record<string, TextDraft>>({}),
    images = ref<Record<string, string[]>>({}),
    files = ref<Record<string, FileAttachment[]>>({}),
    saved = ref<Record<string, Recovery>>({})
  function draft(row: SessionRef | null) {
    return row ? (drafts.value[sessionKey(row.target, row.epoch, row.threadId)]?.text ?? '') : ''
  }
  function attachments(row: SessionRef | null) {
    return row ? (images.value[sessionKey(row.target, row.epoch, row.threadId)] ?? []) : []
  }
  function fileAttachments(row: SessionRef | null) {
    return row ? (files.value[sessionKey(row.target, row.epoch, row.threadId)] ?? []) : []
  }
  function updateDraft(target: string, epoch: string, thread: string, value: string) {
    const key = sessionKey(target, epoch, thread)
    if (value) drafts.value[key] = { text: value, account: accountScope({ target, epoch }) }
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
  function observeAccount(scope: EnvironmentScope, account: string | null) {
    const { target, epoch } = scope
    for (const [key, entry] of Object.entries(drafts.value)) {
      const [owner, previous, thread] = JSON.parse(key) as [string, string, string]
      if (owner !== target) continue
      if (entry.account && entry.account !== account) forget({ target, epoch: previous, threadId: thread })
      else if (previous === epoch && account) entry.account = account
    }
    for (const [key, entry] of Object.entries(saved.value))
      if (JSON.parse(key)[0] === target && entry.account !== account) delete saved.value[key]
  }
  function discard(ref: SessionRef) {
    delete saved.value[recoveryKey(ref.target, ref.threadId)]
  }
  function forget(ref: SessionRef) {
    const key = sessionKey(ref.target, ref.epoch, ref.threadId)
    delete drafts.value[key]
    delete images.value[key]
    delete files.value[key]
    discard(ref)
  }
  function recoverable(ref: SessionRef) {
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    return !!entry && entry.originEpoch !== ref.epoch && entry.account === accountScope(ref) && !draft(ref)
  }
  function recover(ref: SessionRef, verifiedAccount: string | null) {
    if (!recoverable(ref) || verifiedAccount !== accountScope(ref)) return
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    updateDraft(ref.target, ref.epoch, ref.threadId, entry.text)
    discard(ref)
  }
  function prune(versions: EnvironmentVersions, authorized: ReadonlySet<string>) {
    const keys = new Set([
      ...Object.keys(drafts.value),
      ...Object.keys(images.value),
      ...Object.keys(files.value),
    ])
    for (const key of keys) {
      const [target, epoch, thread] = JSON.parse(key) as [string, string, string]
      const allowed = authorized.has(target)
      if (allowed && (!versions[target] || currentScope({ target, epoch }, versions))) continue
      const entry = drafts.value[key]
      delete drafts.value[key]
      delete images.value[key]
      delete files.value[key]
      if (allowed && entry?.account)
        saved.value[recoveryKey(target, thread)] = {
          text: entry.text,
          account: entry.account,
          originEpoch: epoch,
        }
    }
    for (const key of Object.keys(saved.value))
      if (!authorized.has(JSON.parse(key)[0])) delete saved.value[key]
  }
  function clear() {
    drafts.value = {}
    images.value = {}
    files.value = {}
    saved.value = {}
  }
  onBeforeUnmount(clear)
  return {
    draft,
    attachments,
    fileAttachments,
    updateDraft,
    updateImages,
    updateFiles,
    observeAccount,
    recoverable,
    recover,
    discard,
    forget,
    prune,
    clear,
  }
}
