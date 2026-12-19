import { onBeforeUnmount, ref } from 'vue'
import {
  currentScope,
  sessionKey,
  type SessionRef,
  type EnvironmentScope,
  type EnvironmentVersions,
} from '../domain/scope'
import type { FileAttachment } from '../domain/fileAttachments'

type Content = { text: string; images: string[]; files: FileAttachment[] }
type Draft = Content & {
  account: string | null
  revision: number
  alternatives: { content: Content; original: boolean }[]
}
export type FrozenDraft = { content: Content; revision: number; account: string | null }
type Recovery = { text: string; account: string; originEpoch: string }
const recoveryKey = (target: string, thread: string) => JSON.stringify([target, thread])
const keyOf = (row: SessionRef) => sessionKey(row.target, row.epoch, row.threadId)
const empty = (): Content => ({ text: '', images: [], files: [] })
const hasInput = (entry: Content) => !!(entry.text || entry.images.length || entry.files.length)
const content = ({ text, images, files }: Content): Content => ({
  text,
  images: [...images],
  files: [...files],
})

export function useSessionDrafts(accountScope: (scope: EnvironmentScope) => string | null) {
  const drafts = ref(new Map<string, Draft>())
  const saved = ref<Record<string, Recovery>>({})
  let revision = 0
  const read = (row: SessionRef | null) => (row ? drafts.value.get(keyOf(row)) : undefined)
  const draft = (row: SessionRef | null) => read(row)?.text ?? ''
  const attachments = (row: SessionRef | null) => read(row)?.images ?? []
  const fileAttachments = (row: SessionRef | null) => read(row)?.files ?? []
  function update(row: SessionRef, change: Partial<Content>) {
    const previous = read(row)
    const account = accountScope(row)
    const entry =
      previous && (!previous.account || previous.account === account)
        ? previous
        : { ...empty(), alternatives: [] }
    drafts.value.set(keyOf(row), { ...entry, ...change, account, revision: ++revision })
  }
  function updateDraft(target: string, epoch: string, threadId: string, text: string) {
    update({ target, epoch, threadId }, { text })
  }
  function removeAttachment(scope: SessionRef, index: number, image: boolean) {
    update(
      scope,
      image
        ? { images: attachments(scope).filter((_, i) => i !== index) }
        : { files: fileAttachments(scope).filter((_, i) => i !== index) },
    )
  }
  function updateImages(target: string, epoch: string, threadId: string, value: string[]) {
    update({ target, epoch, threadId }, { images: [...value] })
  }
  function updateFiles(target: string, epoch: string, threadId: string, value: FileAttachment[]) {
    update({ target, epoch, threadId }, { files: [...value] })
  }
  // Clear all three fields synchronously, before the asynchronous turn preflight.
  // Even typing and erasing a new draft changes its revision.
  function freeze(row: SessionRef): FrozenDraft {
    const snapshot = content(read(row) ?? empty())
    update(row, empty())
    return { content: snapshot, revision, account: accountScope(row) }
  }
  function reject(row: SessionRef, frozen: FrozenDraft) {
    const entry = read(row)
    if (!entry || (frozen.account && frozen.account !== accountScope(row))) return
    if (entry.revision === frozen.revision && !hasInput(entry)) update(row, frozen.content)
    else entry.alternatives.unshift({ content: frozen.content, original: false })
  }
  function alternative(row: SessionRef) {
    const entry = read(row)
    const first = entry?.alternatives[0]
    return first ? (first.original ? '切回原草稿' : '找回未发送草稿') : ''
  }
  function swap(row: SessionRef) {
    const entry = read(row)
    if (!entry || (entry.account && entry.account !== accountScope(row))) return
    const next = entry.alternatives.shift()
    if (!next) return
    if (hasInput(entry)) entry.alternatives.push({ content: content(entry), original: !next.original })
    update(row, next.content)
  }
  function observeAccount(scope: EnvironmentScope, account: string | null) {
    const { target, epoch } = scope
    for (const [key, entry] of drafts.value) {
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
    drafts.value.delete(keyOf(ref))
    discard(ref)
  }
  function recoverable(ref: SessionRef) {
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    return (
      !!entry &&
      entry.originEpoch !== ref.epoch &&
      entry.account === accountScope(ref) &&
      !hasInput(read(ref) ?? empty())
    )
  }
  function recover(ref: SessionRef, verifiedAccount: string | null) {
    if (!recoverable(ref) || verifiedAccount !== accountScope(ref)) return
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    updateDraft(ref.target, ref.epoch, ref.threadId, entry.text)
    discard(ref)
  }
  function prune(versions: EnvironmentVersions, authorized: ReadonlySet<string>) {
    for (const [key, entry] of drafts.value) {
      const [target, epoch, thread] = JSON.parse(key) as [string, string, string]
      const allowed = authorized.has(target)
      if (allowed && (!versions[target] || currentScope({ target, epoch }, versions))) continue
      drafts.value.delete(key)
      if (allowed && entry.account && entry.text)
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
    drafts.value.clear()
    saved.value = {}
  }
  onBeforeUnmount(clear)
  return {
    hasDraft: () =>
      Object.keys(saved.value).length > 0 ||
      [...drafts.value.values()].some((entry) => hasInput(entry) || entry.alternatives.length),
    draft,
    attachments,
    fileAttachments,
    updateDraft,
    removeAttachment,
    updateImages,
    updateFiles,
    freeze,
    reject,
    alternative,
    swap,
    observeAccount,
    recoverable,
    recover,
    discard,
    forget,
    prune,
    clear,
  }
}
