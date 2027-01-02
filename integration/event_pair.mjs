// No intercepts or recorded payloads. The normal two-device workflow closes the first socket.
import { client, until, verify } from './interaction_pair.mjs'
import { check, narrow, origin, pair } from './registry_fixture.mjs'

const positive = (v) => Number.isSafeInteger(v) && v > 0
const scopeMatches = (peer, value) =>
  value?.target === peer.target && value.threadId === peer.thread && value.epoch === peer.epoch

function observe(peer) {
  const sockets = []
  peer.page.on('websocket', (socket) => {
    const w = {
      changed: 0,
      selected: new Set(),
      live: new Map(),
      pings: new Set(),
      pongs: new Set(),
      visible: false,
      initial: 0,
      invalid: false,
      recovery: false,
    }
    sockets.push(w)
    if (socket.url() !== origin.replace('https:', 'wss:') + '/api/v2/events') w.invalid = true
    function record(sent) {
      return ({ payload }) => {
        try {
          if (typeof payload !== 'string') throw Error()
          const v = JSON.parse(payload)
          if (sent) {
            switch (v.type) {
              case 'workbench.visibility':
                if (typeof v.visible !== 'boolean') throw Error()
                w.visible ||= v.visible
                break
              case 'workbench.ping':
                if (!positive(v.sequence) || w.pings.has(v.sequence)) throw Error()
                w.pings.add(v.sequence)
                break
              case 'transcript.subscribe':
                if (!positive(v.subscription)) throw Error()
                if (v.scope !== null) {
                  if (!scopeMatches(peer, v.scope) || !w.recovery || !v.transcriptRecoveryV1) throw Error()
                  w.selected.add(v.subscription)
                }
                break
              default:
                throw Error()
            }
            return
          }
          if (v.schemaVersion !== 2) throw Error()
          switch (v.type) {
            case 'targets.changed': {
              const item = v.targets[peer.target]
              if (
                Object.keys(v.targets).length !== 1 ||
                item?.epoch !== peer.epoch ||
                ![item.revision, item.catalogRevision, item.preferencesRevision].every(
                  (n) => Number.isSafeInteger(n) && n >= 0,
                )
              )
                throw Error()
              w.changed++
              w.recovery ||= v.transcriptRecoveryV1 === true
              break
            }
            case 'workbench.pong':
              if (!w.pings.has(v.sequence) || w.pongs.has(v.sequence)) throw Error()
              w.pongs.add(v.sequence)
              break
            case 'transcript.live': {
              if (
                !w.selected.has(v.subscription) ||
                v.targetId !== peer.target ||
                v.threadId !== peer.thread ||
                v.epoch !== peer.epoch ||
                typeof v.reset !== 'boolean' ||
                !positive(v.seq) ||
                !Array.isArray(v.turns) ||
                typeof v.streamId !== 'string' ||
                !v.streamId
              )
                throw Error()
              const prev = w.live.get(v.subscription)
              if (!prev) {
                if (!v.reset || v.resetReason !== 'initial' || v.baseSeq != null || v.seq !== 1)
                  throw Error()
                ++w.initial
              } else {
                if (v.streamId !== prev.id || v.seq < prev.seq) throw Error()
                if (
                  !v.reset &&
                  (v.baseSeq !== prev.seq || v.seq !== prev.seq + Number(v.turns.length > 0))
                )
                  throw Error()
              }
              w.live.set(v.subscription, { id: v.streamId, seq: v.seq })
              break
            }
            case 'mutes.changed':
              if (!positive(v.revision)) throw Error()
              break
            default:
              throw Error()
          }
        } catch {
          w.invalid = true
        }
      }
    }
    socket.on('framesent', record(true))
    socket.on('framereceived', record(false))
  })
  return sockets
}

await pair(() =>
  client(narrow, (a) =>
    client(false, async (b) => {
      const sockets = observe(a)
      await verify(a, b, true)
      const live = sockets.at(-1)
      check('INT.E00.reconnected', sockets.length === 1 && !!live, '首端断线后只有一条新建事件连接')
      check('INT.E03.visibility', live.visible, '重连后上报页面可见')
      check('INT.E04.versions', live.changed > 0 && live.recovery, '当前目标、代次及目录和偏好修订')
      check('INT.E01.scope', live.selected.size > 0, '本次订阅明确指向同一合成目标和会话')
      await until(() => live.initial > 0 || live.invalid)
      check(
        'INT.E05.initial',
        live.initial > 0 && !live.invalid,
        '新订阅接收合法恢复初帧，核对订阅、窗口、序号和作用域',
      )
      const before = live.pings.size
      await a.page.evaluate(() => window.dispatchEvent(new Event('online')))
      await until(() => live.pings.size > before && live.pongs.size === live.pings.size)
      check(
        'INT.E02.E06.pong',
        !live.invalid && sockets.length === 1 && live.pings.size === before + 1,
        '模拟浏览器联网通知，复用当前连接且心跳序号逐一匹配',
      )
    }),
  ),
)
