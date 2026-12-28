import { ApiError, definitelyNotSent } from '../../shared/requestFailure'
import { deviceLifetime, request } from '../http/client'
import { opaqueId } from '../../shared/browser/opaqueId'
import type { ApiSchema } from './schema'
import type { ReadingMark, ReadingPort, ReadingTarget, ReadingSnapshot } from '../../ports/reading'

function url({ session: { target, threadId, epoch }, archived, account }: ReadingTarget) {
  return (
    `/api/v2/targets/${encodeURIComponent(target)}/threads/${encodeURIComponent(threadId)}/reading?` +
    new URLSearchParams({ epoch, scope: account, archived: String(archived) })
  )
}

function readMark(mark: ReadingMark | null) {
  if (mark === null) return null
  const { turn, item, width, block, fraction, offset, pages } = mark
  if (
    typeof turn !== 'string' ||
    typeof item !== 'string' ||
    [...turn].length > 512 ||
    [...item].length > 512 ||
    !Number.isFinite(offset) ||
    !Number.isFinite(fraction) ||
    fraction < 0 ||
    fraction > 1 ||
    ![width, block, pages].every(Number.isSafeInteger) ||
    width < 0 ||
    block < -1 ||
    pages < 1
  )
    throw new Error()
  // History may retain a location, never additional response fields.
  return { turn, item, width, block, fraction, offset, pages }
}

function snapshot(data: ApiSchema<'ReadingView'>): ReadingSnapshot {
  if (!Number.isSafeInteger(data.revision) || data.revision < 0) throw new Error()
  return { revision: data.revision, mark: readMark(data.mark) }
}

// A JSON round trip can move the last bit of either floating-point coordinate.
// Identifiers and all integer fields still have to match exactly.
function samePosition(a: ReadingMark | null, b: ReadingMark | null) {
  if (!a || !b) return a === b
  const coordinate = (x: number, y: number) => Math.abs(x - y) <= Number.EPSILON * Math.abs(y)
  return (
    a.turn === b.turn &&
    a.item === b.item &&
    a.pages === b.pages &&
    a.width === b.width &&
    a.block === b.block &&
    coordinate(a.fraction, b.fraction) &&
    coordinate(a.offset, b.offset)
  )
}

export const readingPort: ReadingPort = {
  deviceLifetime,
  changeId: opaqueId,
  async read(target, signal) {
    return snapshot(await request(url(target), undefined, 'GET', signal, false))
  },
  async save(target, change) {
    const body: ApiSchema<'ReadingView'> = { revision: change.revision, mark: readMark(change.mark) }
    const data = snapshot(await request(url(target), body, 'PATCH'))
    // Clearing an already empty position may keep the same revision.
    if (
      (data.revision !== change.revision + 1 && (change.mark || data.revision !== change.revision)) ||
      !samePosition(data.mark, body.mark)
    )
      throw new Error()
    return data.revision
  },
  failure(error) {
    if (!(error instanceof ApiError)) return
    if (error.code === 'WEB_SCOPE_NOT_READY' && definitelyNotSent(error)) return 'undispatched'
    if (error.status === 409 && error.code === 'READING_POSITION_CHANGED') return 'conflict'
    if (error.status === 409 && error.code === 'READING_SYNC_DISABLED') return 'disabled'
    if (error.stub || (error.status >= 400 && error.status < 500 && error.status !== 429)) return 'rejected'
  },
}
