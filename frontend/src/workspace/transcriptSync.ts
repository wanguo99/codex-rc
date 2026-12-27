import { computed, provide, watch, type Ref } from 'vue'
import type { ConnectionIssue } from '../ports/realtime'
import { conversationHealth } from '../connectionHealth'
import type { EnvironmentVersions, SessionRef } from '../domain/scope'
import type { OutgoingMessage } from '../features/operations'
import type { useTranscriptReader } from './transcriptStore'

type SyncOptions = {
  scope: () => SessionRef | null
  reader: ReturnType<typeof useTranscriptReader>
  visibleOutgoing: Readonly<Ref<OutgoingMessage[]>>
  streamIssue: Readonly<Ref<ConnectionIssue | null>>
  probing: Readonly<Ref<boolean>>
  versions: Readonly<Ref<EnvironmentVersions | null>>
}

/** One owner for delivery checks and recovery. All history reads still pass
 * through the reader's single-flight, cursor and retry guards. */
export function useTranscriptSync(options: SyncOptions) {
  const { reader, visibleOutgoing, streamIssue, probing, versions } = options
  const liveHistoryScope = computed(options.scope)
  provide(conversationHealth, (target, epoch) => {
    const scope = liveHistoryScope.value
    if (!scope || scope.target !== target || scope.epoch !== epoch) return
    return {
      live: streamIssue.value
        ? '已中断，等待重连'
        : probing.value
          ? '核验中'
          : reader.liveReady.value
            ? '已收到实时快照'
            : '等待快照',
      history: reader.historyIssue.value
        ? '读取失败，请返回对话重试'
        : reader.busy.value
          ? '读取中'
          : reader.historyRead.value
            ? '最近读取成功'
            : '未读取',
    }
  })
  const awaitingMessageId = computed(() => {
    if (!liveHistoryScope.value) return
    const items = visibleOutgoing.value
    for (let i = items.length - 1; i >= 0; i--) if (items[i].state === 'confirmed') return items[i].id
  })
  // The live stream usually reconciles the bubble before the first read. When
  // storage lags, retry only the selected history, then use the regular refresh.
  const historyRetryDelays = [700, 1800, 4500, 8000]
  let scheduled: number | undefined
  watch([awaitingMessageId, liveHistoryScope], ([id, selection], _previous, cleanup) => {
    if (!id || !selection) return
    const scope = selection
    let attempt = 0
    let cancelled = false
    const current = () => !cancelled && scope === liveHistoryScope.value && awaitingMessageId.value === id
    function queue() {
      if (!current() || attempt >= historyRetryDelays.length) return
      scheduled = window.setTimeout(
        async () => {
          if (!current()) return
          scheduled = undefined
          if (document.visibilityState === 'visible') await reader.load(scope, 'sync')
          if (!reader.liveReady.value) queue()
        },
        reader.liveReady.value ? 2000 : historyRetryDelays[attempt++],
      )
    }
    cleanup(() => {
      cancelled = true
      clearTimeout(scheduled)
      scheduled = undefined
    })
    queue()
  })

  let interruptedRead: SessionRef | null = null
  function connected() {
    const scope = interruptedRead
    interruptedRead = null
    if (
      scope &&
      scope === liveHistoryScope.value &&
      versions.value?.[scope.target]?.epoch === scope.epoch &&
      document.visibilityState === 'visible'
    )
      void reader.load(scope, 'gap')
  }
  function disconnected(updating: boolean) {
    if (updating) {
      if (reader.busy.value) interruptedRead = liveHistoryScope.value
      reader.cancelRead()
    }
    reader.clearLive()
  }
  function poll() {
    const scope = liveHistoryScope.value
    if (scope && scheduled === undefined && (!reader.liveReady.value || awaitingMessageId.value))
      void reader.load(scope, 'sync')
  }
  return { connected, disconnected, poll }
}
