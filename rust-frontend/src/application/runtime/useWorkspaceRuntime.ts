import { ref } from 'vue'

type Runtime = {
  mount(signal: AbortSignal): void
  release(): void
  poll(): void
  probing(): boolean
  begin(): void
  read(signal: AbortSignal): Promise<boolean | undefined>
  finish(success: boolean): void
  report(reason: unknown): void
  defer(): void
}

// One scheduler per authenticated workspace. The Vue root starts it after
// its children are mounted. Revocation and unmount share a single stop path.
export function useWorkspaceRuntime(options: Runtime) {
  const lifetime = new AbortController()
  const refreshing = ref(false)
  const loading = ref(true)
  let mounted = false
  let scope: AbortController | undefined
  let again = false
  let timer: number | undefined
  let interval: number | undefined
  let due = Infinity
  let last = -Infinity

  function scheduleRefresh(delay: number) {
    const next = performance.now() + delay
    if (lifetime.signal.aborted || (timer !== undefined && due <= next)) return
    clearTimeout(timer)
    due = next
    timer = window.setTimeout(() => {
      timer = undefined
      due = Infinity
      if (document.visibilityState === 'hidden') options.defer()
      else void refresh()
    }, delay)
  }
  function schedule() {
    scheduleRefresh(250)
  }
  function scheduleLive(targets: number) {
    const gap = Math.max(6000, 1500 * targets)
    scheduleRefresh(Math.max(250, last + gap - performance.now()))
  }
  async function refresh() {
    if (lifetime.signal.aborted) return
    if (scope) {
      again = true
      return
    }
    last = performance.now()
    const controller = (scope = new AbortController())
    refreshing.value = true
    let success = false
    try {
      options.begin()
      success = !!(await options.read(controller.signal))
    } catch (error) {
      if (!controller.signal.aborted) {
        controller.abort()
        options.report(error)
      }
    } finally {
      scope = undefined
      refreshing.value = false
      loading.value = false
      if (!lifetime.signal.aborted) {
        options.finish(success && !controller.signal.aborted)
        if (again) {
          again = false
          schedule()
        }
      }
    }
  }
  function start() {
    if (lifetime.signal.aborted || mounted) return
    mounted = true
    try {
      options.mount(lifetime.signal)
    } catch (error) {
      stop()
      throw error
    }
    if (lifetime.signal.aborted) return
    interval = window.setInterval(() => {
      if (document.visibilityState === 'visible' && !options.probing()) options.poll()
    }, 10000)
    void refresh()
  }
  function stop() {
    if (lifetime.signal.aborted) return
    lifetime.abort()
    scope?.abort()
    clearTimeout(timer)
    clearInterval(interval)
    options.release()
  }

  return {
    start,
    stop,
    get active() {
      return !lifetime.signal.aborted
    },
    loading,
    refreshing,
    refresh,
    cancel: () => scope?.abort(),
    schedule,
    scheduleLive,
  }
}
