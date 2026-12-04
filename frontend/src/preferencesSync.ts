import { ref, watch, type Ref } from 'vue'
import { ApiError, request, type ApiSchema } from './api'
import { normalizeTagPreferences } from './sessionTags'
import { loadPreferences, savePreferences, type Preferences } from './preferences'

type Shared = Omit<Preferences, 'collapsed'>
type Remote = ApiSchema<'PreferencesResponse'>
const SCOPE = 'codex-rc.pref-scope.v1'
const shared = (p: Preferences): Shared => ({
  pins: p.pins,
  manualOrder: p.manualOrder,
  hidden: p.hidden,
  tags: p.tags,
  tagAssignments: p.tagAssignments,
  seen: p.seen,
})
export function usePreferencesSync(prefs: Ref<Preferences>) {
  const notice = ref('')
  let remote: Remote | null = null,
    timer: number | undefined,
    applying = false,
    writing = false,
    pending = false,
    version = -1,
    generation = 0
  let lastShared = JSON.stringify(shared(prefs.value))
  function apply(r: Remote) {
    applying = true
    try {
      prefs.value = {
        pins: r.data.pins ?? [],
        ...normalizeTagPreferences(r.data),
        seen: r.data.seen ?? {},
        manualOrder: r.data.manualOrder ?? [],
        collapsed: prefs.value.collapsed,
      }
      lastShared = JSON.stringify(shared(prefs.value))
      savePreferences(prefs.value)
    } finally {
      applying = false
    }
  }
  function reset() {
    generation++
    clearTimeout(timer)
    timer = undefined
    remote = null
    pending = false
    version = -1
    notice.value = ''
    lastShared = JSON.stringify(shared(prefs.value))
  }
  async function pull(revision: number, force = false) {
    if (!force && (version === revision || writing || pending)) return
    const started = generation
    try {
      const r = await request<Remote>('/api/v1/preferences')
      if (started !== generation || !r.scope || !r.data || pending || writing) return
      let previous: string | null = null
      try {
        previous = localStorage.getItem(SCOPE)
        localStorage.setItem(SCOPE, r.scope)
      } catch {
        /* storage unavailable */
      }
      remote = r
      version = revision
      if (r.revision === 0 && (!previous || previous === r.scope) && r.writable) {
        pending = true
        schedule()
      } else apply(r)
      notice.value = r.writable ? '已跨设备同步' : '当前设备仅同步查看'
    } catch (e) {
      if (started === generation) {
        remote = null
        notice.value = '本机界面设置'
        if (!(e instanceof ApiError && [404, 409, 503].includes(e.status))) notice.value = '偏好同步暂不可用'
      }
    }
  }
  function schedule() {
    if (!remote?.writable) return
    clearTimeout(timer)
    timer = window.setTimeout(() => {
      void flush()
    }, 450)
  }
  async function flush() {
    if (!remote?.writable || !pending || writing) return
    const started = generation
    writing = true
    pending = false
    const r = remote
    try {
      const result = await request<Remote>(
        '/api/v1/preferences',
        { revision: r.revision, scope: r.scope, data: shared(prefs.value) },
        'PATCH',
      )
      if (started !== generation) return
      remote = { ...result, writable: true }
      if (!pending) apply(result)
      notice.value = '已跨设备同步'
    } catch (e) {
      if (started !== generation) return
      if (e instanceof ApiError && e.status === 409) {
        try {
          const latest = await request<Remote>('/api/v1/preferences')
          if (started !== generation) return
          remote = latest
          pending = false
          apply(latest)
          notice.value = '其他设备已更新设置，已重新加载；请重新应用本次修改。'
        } catch {
          notice.value = '偏好同步冲突，保留本机设置。'
        }
      } else notice.value = '偏好同步失败，已保留本机设置。'
    } finally {
      writing = false
      if (pending) schedule()
    }
  }
  watch(
    prefs,
    () => {
      if (applying) return
      savePreferences(prefs.value)
      const value = JSON.stringify(shared(prefs.value))
      if (value === lastShared) return
      lastShared = value
      if (remote?.writable) {
        pending = true
        schedule()
      }
    },
    { deep: true, flush: 'sync' },
  )
  function accountChanged() {
    reset()
    prefs.value = loadPreferences()
  }
  return { notice, pull, reset, accountChanged }
}
