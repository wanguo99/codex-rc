import type { HistoryPage } from '../domain/session'
import type { SessionRef } from '../domain/scope'
import type { ReadingMark } from './readingPositions'
import type { PageBoundary } from './timelineBudget'

export type TimelineBinding = { account: string; revision: number }
type Snapshot = {
  pages: HistoryPage[]
  depth: number
  anchor: ReadingMark | null
  trimmed?: number[]
  boundaries?: PageBoundary[]
}
type Entry = { ref: SessionRef; binding: TimelineBinding; bytes: Uint8Array }
const KiB = 1024
const MiB = KiB * KiB
const MAX_BYTES = 20 * MiB
const MAX_VIEW = 4 * MiB
const MAX_VIEWS = 10

// Only the fields of the projected chat history and its reading anchor survive a switch.
// No live decoder, operation states, expanded tool output, image bytes or Vue instances.
const fields = [
  'pages',
  'trimmed',
  'boundaries',
  'depth',
  'anchor',
  'turn',
  'item',
  'width',
  'block',
  'offset',
  'fraction',
  'turns',
  'nextCursor',
  'items',
  'id',
  'status',
  'failureMessage',
  'startedAt',
  'completedAt',
  'durationMs',
  'hasActivity',
  'truncatedItems',
  'actualModel',
  'type',
  'text',
  'imageLines',
  'clientId',
  'startedAtMs',
  'completedAtMs',
  'truncatedText',
]

export function sameBinding(left: TimelineBinding, right?: TimelineBinding) {
  return right?.account === left.account && right.revision === left.revision
}

function encode(snapshot: Snapshot) {
  // Skip oversized histories before allocating an additional serialized copy.
  let length = 0
  for (const page of snapshot.pages)
    for (const turn of page.turns) {
      length += turn.failureMessage?.length ?? 0
      for (const item of turn.items) {
        if (item.type !== 'userMessage' && item.type !== 'agentMessage') return
        length += (item.text?.length ?? 0) + (item.imageLines?.length ?? 0)
        if (length > MAX_VIEW) return
      }
    }
  if (!length) return
  const json = JSON.stringify(snapshot, fields)
  if (json.length > MAX_VIEW) return
  const bytes = new TextEncoder().encode(json)
  if (bytes.length <= MAX_VIEW) return bytes
}

// Created by a single identity-keyed workspace. The selected view occupies a slot but
// never has a second retained copy. The byte budget covers the actual UTF-8 payloads.
export function createTimelineCache() {
  const entries = new Map<string, Entry>()
  let size = 0
  const key = (ref: SessionRef) => JSON.stringify([ref.target, ref.threadId])
  const matches = (entry: Entry, ref: SessionRef, binding?: TimelineBinding) =>
    entry.ref.epoch === ref.epoch && sameBinding(entry.binding, binding)
  function remove(id: string) {
    const entry = entries.get(id)
    if (entry) {
      entries.delete(id)
      size -= entry.bytes.byteLength
    }
    return entry
  }
  function prune(valid: (ref: SessionRef) => TimelineBinding | undefined) {
    for (const [id, entry] of entries) if (!matches(entry, entry.ref, valid(entry.ref))) remove(id)
  }
  function park(ref: SessionRef, binding: TimelineBinding, snapshot: Snapshot) {
    const id = key(ref)
    remove(id)
    const bytes = encode(snapshot)
    if (!bytes) return
    const { target, threadId, epoch } = ref
    entries.set(id, {
      ref: { target, threadId, epoch },
      binding: { account: binding.account, revision: binding.revision },
      bytes,
    })
    size += bytes.byteLength
    while (entries.size > MAX_VIEWS || size > MAX_BYTES) remove(entries.keys().next().value!)
  }
  function select(ref: SessionRef, binding?: TimelineBinding) {
    const id = key(ref)
    const entry = entries.get(id)
    if (entry && matches(entry, ref, binding)) return true
    remove(id)
    if (entries.size === MAX_VIEWS) remove(entries.keys().next().value!)
    return false
  }
  function take(ref: SessionRef, binding?: TimelineBinding): Snapshot | undefined {
    const entry = remove(key(ref))
    if (entry && matches(entry, ref, binding)) return JSON.parse(new TextDecoder().decode(entry.bytes))
  }
  return {
    park,
    select,
    take,
    prune,
    forget(ref: SessionRef) {
      remove(key(ref))
    },
    clear() {
      entries.clear()
      size = 0
    },
    get count() {
      return entries.size
    },
    get byteLength() {
      return size
    },
  }
}
