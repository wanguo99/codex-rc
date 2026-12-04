import { ref, watch, type Ref } from 'vue'
import { ApiError, request, type ApiSchema } from './api'
import { normalizeTagPreferences } from './sessionTags'
import {
  clearDevicePreferences,
  emptyPreferences,
  loadPreferences,
  migratePreferences,
  preferencesKey,
  savePreferences,
  type Preferences,
} from './preferences'

type Shared = Omit<Preferences, 'collapsed'>
type Remote = ApiSchema<'PreferencesResponse'>
const shared = (p: Preferences): Shared => ({
  pins: p.pins,
  manualOrder: p.manualOrder,
  hidden: p.hidden,
  tags: p.tags,
  tagAssignments: p.tagAssignments,
  seen: p.seen,
})
export function usePreferencesSync(
  prefs: Ref<Preferences>,
  device: () => string | null,
  onAccountChange: () => void,
) {
  const notice = ref('')
  let remote: Remote | null = null,
    timer: number | undefined,
    applying = false,
    writing = false,
    pending = false,
    version = -1,
    generation = 0
  let key: string | null = null
  let context = ''
  let caching = true
  let lastShared = JSON.stringify(shared(prefs.value))
  function activate(next: string | null, force = false) {
    if (!force && next === key) return
    applying = true
    key = next
    try {
      prefs.value = key && caching ? loadPreferences(key) : emptyPreferences()
      lastShared = JSON.stringify(shared(prefs.value))
    } finally {
      applying = false
    }
  }
  function persist() {
    if (key && caching) savePreferences(prefs.value, key)
  }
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
      persist()
    } finally {
      applying = false
    }
  }
  function reset() {
    generation++
    clearTimeout(timer)
    timer = undefined
    remote = null
    writing = false
    pending = false
    version = -1
    notice.value = ''
    context = ''
    activate(null, true)
    lastShared = JSON.stringify(shared(prefs.value))
  }
  async function pull(revision: number, epoch: string) {
    const owner = device()
    const next = JSON.stringify([owner, epoch])
    if (next !== context) {
      reset()
      context = next
    }
    if (version === revision || writing || pending) return
    const started = generation
    try {
      const r = await request<Remote>('/api/v1/preferences')
      if (started !== generation || !r.scope || !r.data || pending || writing) return
      const accountKey = owner ? preferencesKey(owner, r.scope, true) : null
      if (key && key !== accountKey) onAccountChange()
      if (accountKey && caching && r.writable) migratePreferences(accountKey, r.scope)
      activate(accountKey)
      remote = r
      version = revision
      if (
        r.revision === 0 &&
        r.writable &&
        JSON.stringify(shared(prefs.value)) !== JSON.stringify(shared(emptyPreferences()))
      ) {
        pending = true
        schedule()
      } else apply(r)
      notice.value = r.writable ? '已跨设备同步' : '当前设备仅同步查看'
    } catch (e) {
      if (started === generation) {
        if (e instanceof ApiError && e.status === 404 && owner && epoch && !remote)
          activate(preferencesKey(owner, epoch, false))
        else if (key && e instanceof ApiError && [401, 403, 409].includes(e.status)) {
          activate(null)
          onAccountChange()
        }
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
          if (latest.scope !== r.scope) {
            onAccountChange()
            reset()
            return
          }
          remote = latest
          pending = false
          apply(latest)
          notice.value = '其他设备已更新设置，已重新加载；请重新应用本次修改。'
        } catch {
          notice.value = '偏好同步冲突，保留本机设置。'
        }
      } else notice.value = '偏好同步失败，已保留本机设置。'
    } finally {
      if (started === generation) {
        writing = false
        if (pending) schedule()
      }
    }
  }
  watch(
    prefs,
    () => {
      if (applying) return
      persist()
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
  function clearDevice() {
    const owner = device()
    if (owner) clearDevicePreferences(owner)
    caching = false
    reset()
    applying = true
    prefs.value = emptyPreferences()
    applying = false
  }
  return { notice, pull, reset, clearDevice }
}
