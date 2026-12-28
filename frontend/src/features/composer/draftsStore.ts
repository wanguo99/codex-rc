import { onScopeDispose, ref } from 'vue'
import {
  currentScope,
  scopeTarget,
  sessionRefKey as keyOf,
  type SessionRef,
  type EnvironmentScope,
  type EnvironmentVersions,
} from '../../domain/scope'
import type { FileAttachment } from '../../domain/fileAttachments'

type Content = { text: string; images: string[]; files: FileAttachment[] }
type Draft = Content & {
  account: string | null
}
type Recovery = { text: string; account: string; originEpoch: string }
const recoveryKey = (target: string, thread: string) => JSON.stringify([target, thread])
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
  // Discard is a separate callback. A changed account must be unable to read
  // or freeze the old content even before that callback runs.
  function read(row: SessionRef | null) {
    if (!row) return
    const entry = drafts.value.get(keyOf(row))
    return entry?.account && entry.account !== accountScope(row) ? undefined : entry
  }
  // An unavailable directory can temporarily withdraw the account from
  // view. Never let a blank editor overwrite its still-retained input.
  function hiddenInput(row: SessionRef) {
    const entry = drafts.value.get(keyOf(row))
    return !!entry && hasInput(entry) && !read(row)
  }
  const draft = (row: SessionRef | null) => read(row)?.text ?? ''
  const attachments = (row: SessionRef | null) => read(row)?.images ?? []
  const fileAttachments = (row: SessionRef | null) => read(row)?.files ?? []
  function update(row: SessionRef, change: Partial<Content>) {
    drafts.value.set(keyOf(row), { ...(read(row) ?? empty()), ...change, account: accountScope(row) })
  }
  function updateDraft(scope: SessionRef, text: string) {
    update(scope, { text })
  }
  function removeAttachment(scope: SessionRef, index: number, image: boolean) {
    update(
      scope,
      image
        ? { images: attachments(scope).filter((_, i) => i !== index) }
        : { files: fileAttachments(scope).filter((_, i) => i !== index) },
    )
  }
  function updateAttachments(scope: SessionRef, images: string[], files: FileAttachment[]) {
    update(scope, { images: [...images], files: [...files] })
  }
  // Clear all three fields synchronously, before the asynchronous turn preflight.
  function freeze(row: SessionRef) {
    const snapshot = content(read(row) ?? empty())
    update(row, empty())
    const cleared = read(row)
    return {
      ...snapshot,
      restore() {
        // A new edit, an account change or pruning the old connection retires
        // this slot. Leave that input alone and keep the original in its bubble.
        if (!cleared || read(row) !== cleared || cleared.account !== accountScope(row)) return false
        update(row, snapshot)
        return true
      },
    }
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
      if (scopeTarget(key) === target && entry.account !== account) delete saved.value[key]
  }
  function discard(ref: SessionRef) {
    delete saved.value[recoveryKey(ref.target, ref.threadId)]
  }
  function forget(ref: SessionRef) {
    drafts.value.delete(keyOf(ref))
    discard(ref)
  }
  function forgetTarget(target: string) {
    for (const k of drafts.value.keys()) if (scopeTarget(k) === target) drafts.value.delete(k)
    for (const k of Object.keys(saved.value)) if (scopeTarget(k) === target) delete saved.value[k]
  }
  function recoverySource(ref: SessionRef) {
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    return entry && entry.originEpoch !== ref.epoch && entry.account === accountScope(ref) ? entry : undefined
  }
  function recoverable(ref: SessionRef) {
    return !!recoverySource(ref) && !hasInput(read(ref) ?? empty())
  }
  function recover(ref: SessionRef, verifiedAccount: string | null) {
    if (!recoverable(ref) || verifiedAccount !== accountScope(ref)) return
    const entry = saved.value[recoveryKey(ref.target, ref.threadId)]
    updateDraft(ref, entry.text)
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
    for (const key of Object.keys(saved.value)) if (!authorized.has(scopeTarget(key))) delete saved.value[key]
  }
  function clear() {
    drafts.value.clear()
    saved.value = {}
  }
  onScopeDispose(clear)
  return {
    hiddenInput,
    hasDraft: () => Object.keys(saved.value).length > 0 || [...drafts.value.values()].some(hasInput),
    draft,
    attachments,
    fileAttachments,
    updateDraft,
    removeAttachment,
    updateAttachments,
    freeze,
    observeAccount,
    recoverySource,
    recoverable,
    recover,
    discard,
    forget,
    forgetTarget,
    prune,
    clear,
  }
}
