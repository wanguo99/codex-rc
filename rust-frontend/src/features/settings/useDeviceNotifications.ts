import { onBeforeUnmount, onMounted, ref } from 'vue'
import type { NotificationChange, NotificationPort, NotificationStatus } from '../../ports/notifications'
import { enablePush, removePush, supportsPush } from '../../shared/browser/push'

export function useDeviceNotifications(port: NotificationPort) {
  const state = ref<NotificationStatus>()
  const busy = ref(false)
  const message = ref('')
  const bark = ref('')
  const supported = supportsPush()
  const denied = ref(supported && Notification.permission === 'denied')
  const panel = new AbortController()
  const signal = AbortSignal.any([panel.signal, port.deviceLifetime()])
  signal.addEventListener(
    'abort',
    () => {
      bark.value = ''
      state.value = undefined
    },
    { once: true },
  )
  onBeforeUnmount(() => panel.abort())

  async function run(action: () => Promise<void>) {
    if (busy.value || signal.aborted) return
    busy.value = true
    message.value = ''
    try {
      await action()
    } catch {
      if (!signal.aborted) message.value = '操作未确认，请检查网络和系统通知权限后重新打开设置。'
    } finally {
      busy.value = false
    }
  }

  async function read() {
    const current = await port.read(signal)
    if (!signal.aborted) state.value = current
  }
  function load() {
    return run(read)
  }
  onMounted(load)

  async function change(body: NotificationChange) {
    // A dispatched write may still finish after unmount. Never replay it or
    // start the next browser operation on behalf of a detached panel.
    signal.throwIfAborted()
    const current = await port.change(body)
    signal.throwIfAborted()
    state.value = current
  }
  function togglePush() {
    void run(async () => {
      const current = state.value
      if (!current) return
      if (current.enabled) {
        await change({ subscription: null })
        signal.throwIfAborted()
        await removePush(signal)
        return
      }
      const subscription = await enablePush(current.publicKey, signal)
      signal.throwIfAborted()
      if (subscription === 'permission') {
        denied.value = Notification.permission === 'denied'
        message.value = '未获得通知权限。'
      } else if (subscription === 'worker') {
        message.value = '通知服务尚未就绪，请刷新页面后再试。'
      } else {
        await change({ subscription })
      }
    })
  }
  function toggleBark() {
    void run(async () => {
      const barkKey = state.value?.bark ? null : bark.value.trim()
      bark.value = ''
      await change({ barkKey })
    })
  }
  function test() {
    void run(async () => {
      const channel = await port.test()
      signal.throwIfAborted()
      message.value = {
        web: '系统推送服务已接收，请查看本机通知。',
        bark: 'Bark 已接收，请查看手机通知。',
        failed: '发送失败，请检查通知权限或 Bark 密钥。',
      }[channel]
      await read()
    })
  }
  return { state, busy, message, bark, supported, denied, load, togglePush, toggleBark, test }
}
