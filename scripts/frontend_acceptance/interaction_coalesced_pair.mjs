import assert from 'node:assert/strict'
import { button, check, narrow, mode, pair } from './registry_fixture.mjs'
import { client, one, open, cleared, peersAgree, until, stage, completeIndex } from './interaction_pair.mjs'
import { same, blocked, clean, dismiss, close, question } from './interaction_dismissal_pair.mjs'

const header = (p) => button(p.page, '查看待处理交互')
const indexed = (p, key) =>
  completeIndex(p, (v) => one(v.items)?.threadId === p.thread && one(one(v.items).pendingKeys) === key)
const version = (p) => p.streams.at(-1)?.versions?.[p.target]?.revision

// Hold only actual complete, empty H070 reads for this target. Do not alter the
// response, the WSS stream, H091 reads, the POST or any request metadata.
async function delayEmpty(p) {
  await p.page.evaluate(
    ({ index, detail, target, epoch, thread, old }) => {
      if ([index, detail].some((url) => new URL(url).origin !== location.origin))
        throw Error('unexpected origin')
      const original = window.fetch
      let release
      const wait = new Promise((resolve) => {
        release = resolve
      })
      const state = {
        held: 0,
        returned: 0,
        emptyDetails: 0,
        revision: -1,
        watch: false,
        replayed: false,
        released: false,
      }
      const observer = new MutationObserver(() => {
        if (state.watch && document.querySelector('.interaction-dock')?.textContent.includes(old))
          state.replayed = true
      })
      observer.observe(document.body, { childList: true, subtree: true, characterData: true })
      window.indexGate = {
        state,
        release() {
          state.released = true
          window.fetch = original
          release()
        },
        stop() {
          observer.disconnect()
        },
      }
      window.fetch = async (...args) => {
        const response = await original(...args)
        if (state.released || !response.ok || ![index, detail].includes(response.url)) return response
        const data = await response.clone().json()
        if (data.targetId !== target || data.epoch !== epoch) return response
        if (response.url === detail) {
          if (
            data.threadId === thread &&
            data.attached &&
            !data.pendingUncertain &&
            !data.needsAttention &&
            !data.pending.length
          )
            state.emptyDetails++
        } else if (data.complete && !data.items.length) {
          state.held++
          state.revision = Math.max(state.revision, data.revision)
          await wait
          state.returned++
        }
        return response
      }
    },
    {
      index: p.base + '/pending',
      detail: p.path + '/interactions',
      target: p.target,
      epoch: p.epoch,
      thread: p.thread,
      old: question('revised'),
    },
  )
}
const info = (p) => p.page.evaluate(() => window.indexGate.state)
async function retired(p) {
  const held = await until(async () => {
    const s = await info(p)
    if (s.held && s.emptyDetails && !s.returned && s.revision >= 0) return s
  })
  await p.dock.waitFor({ state: 'detached' })
  await header(p).waitFor()
  await p.page.evaluate(() => {
    window.indexGate.state.watch = true
  })
  return held.revision
}
async function freshVersion(p, revision) {
  const seen = await until(() => version(p) > revision && version(p))
  await p.page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
  return seen
}
async function coalesced(a, b) {
  const peers = [a, b]
  await stage('original')
  const original = await same(a, b, 'original')
  await stage('revised')
  const rows = await same(a, b, 'revised', original)
  const key = rows[0].key
  const previous = await Promise.all(peers.map((p) => indexed(p, key)))
  // An explicit dismissal need not advance the environment revision.
  // A newer signed question posted by the synthetic daemon must advance it.
  await Promise.all(peers.map(delayEmpty))
  let empty, changed
  try {
    const sent = await dismiss(b, rows[1])
    empty = await Promise.all(peers.map(retired))
    check(
      'FE7-coalesced-empty',
      sent && clean(a, b, 1) && empty.every((revision, i) => revision >= previous[i].revision),
      '双方仍保留旧键入口，真实空 H070 在页内暂缓消费，双方已收空 H091 并撤下旧题，仅有一次显式关闭',
    )
    await stage('restored')
    changed = await Promise.all(peers.map((p, i) => freshVersion(p, empty[i])))
    check(
      'FE7-coalesced-version',
      changed.every((revision, i) => revision > empty[i]) && clean(a, b, 1),
      '旧空索引仍未交付时双方 WSS 先到新修订，期间没有自动响应',
    )
  } finally {
    await Promise.all(peers.map((p) => p.page.evaluate(() => window.indexGate.release())))
  }
  const incoming = await Promise.all(peers.map((p) => indexed(p, key)))
  const released = await Promise.all(peers.map(info))
  check(
    'FE7-coalesced-index',
    incoming.every(
      (index, i) =>
        index.revision >= changed[i] && released[i].returned === released[i].held && !released[i].replayed,
    ) && clean(a, b, 1),
    '交付旧空索引后双方已收到含同一键的新完整 H070，旧卡没有复现',
  )
  const fresh = await same(a, b, 'restored', rows).catch(() => null)
  const observations = await Promise.all(peers.map(info))
  check(
    'W18-490',
    !!fresh &&
      observations.every((v) => !v.replayed) &&
      (await close(a).isEnabled()) &&
      (await close(b).isEnabled()) &&
      clean(a, b, 1),
    '旧空索引被合并时同号新题仍在双方自动出现，各自核对新关闭版本，旧题不复现也不重放',
  )
  await Promise.all(peers.map((p) => p.page.evaluate(() => window.indexGate.stop())))
  await stage('latest')
  const final = await same(a, b, 'latest', fresh)
  const sent = await dismiss(b, final[1])
  await cleared(a, b)
  check('FE7-coalesced-final', sent && clean(a, b, 2), '只通过显式点击关闭最新版本，两端均已退场')
}
async function verify(a, b, requireCurrent = false) {
  const legacyRust = mode === 'rust' && !requireCurrent
  assert.ok(
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.epoch === b.epoch &&
      a.thread === b.thread &&
      a.target === b.target &&
      peersAgree(a.first, b.first),
  )
  await Promise.all([open(a), open(b)])
  await stage('ready')
  await cleared(a, b)
  if (legacyRust) await blocked(a, b)
  else await coalesced(a, b)
  await stage('final')
  assert.ok(clean(a, b, legacyRust ? 0 : 2))
}
export { verify }
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
