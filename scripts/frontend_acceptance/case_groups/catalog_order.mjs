import { check } from './check.mjs'

export function receipt(mode, result) {
  const incomplete = '会话排序结果不完整，请刷新。'
  const changed = '偏好作用域已变化，请重新核对。'
  const expected = {
    missing: ['W09-226', incomplete],
    duplicate: ['W09-227', incomplete],
    backward: ['W09-228', incomplete],
    fractional: ['W09-229', incomplete],
    unsafe: ['W09-230', incomplete],
    wrongTarget: ['W09-231', incomplete],
    wrongEpoch: ['W09-232', incomplete],
    swapped: ['W09-233', changed],
    extra: ['W09-234', changed],
    omitted: ['W09-235', incomplete],
    wrongScope: ['W09-236', changed],
    stale: ['W09-237', changed],
    skipped: ['W09-238', changed],
  }[mode]
  if (!expected) return
  const [id, notice] = expected
  check(id, result, {
    saved: false,
    writes: 1,
    reads: ['north', 'south', 'north', 'south'],
    ranks: [19, 8],
    notices: [notice, ''],
    released: true,
  })
}
