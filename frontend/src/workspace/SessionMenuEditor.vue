<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { DEFAULT_SESSION_ACTIONS, SESSION_ACTIONS, type SessionAction } from '../appearance'

const props = defineProps<{
  actions: SessionAction[]
  initial: SessionAction[]
  orderOnly: boolean
  catalog: { id: SessionAction; label: string; icon: string }[]
  saving: boolean
  error: string
}>()
const emit = defineEmits<{ save: [actions: SessionAction[]]; cancel: [] }>()
const area = computed(() => (props.orderOnly ? '全部操作' : '常用操作'))
// Keep the snapshot the user started with. A preference sync must not rebase a draft.
const initial = props.initial.join()
const draft = ref([...props.initial])
const conflict = computed(() => {
  const remote = props.actions.join()
  return remote !== initial && remote !== draft.value.join()
})
const selected = computed(() => draft.value.map((id) => props.catalog.find((item) => item.id === id)!))
const heading = useTemplateRef<HTMLElement>('heading')
const list = useTemplateRef<HTMLElement>('list')
const footer = useTemplateRef<HTMLElement>('footer')
const notice = ref('')
const cancelDrag = ref<() => void>()
const locked = computed(() => props.saving || !!cancelDrag.value)

onMounted(() => {
  const body = heading.value?.closest('.session-menu-body')
  if (body) body.scrollTop = 0
  heading.value?.focus({ preventScroll: true })
})
function add(id: SessionAction, label: string) {
  if (props.orderOnly || locked.value || draft.value.includes(id)) return
  draft.value.push(id)
  notice.value = '已添加' + label
}
function restore() {
  draft.value = props.orderOnly ? [...SESSION_ACTIONS] : [...DEFAULT_SESSION_ACTIONS]
  notice.value = '已恢复' + area.value + '的默认顺序'
}
function focusRow(index: number) {
  void nextTick(() => {
    const row = list.value?.children[index]
    const target = row?.querySelector<HTMLElement>('.grip') ?? heading.value
    target?.focus({ preventScroll: true })
    target?.scrollIntoView({ block: 'nearest' })
  })
}
function remove(index: number) {
  if (props.orderOnly || locked.value) return
  notice.value = '已移除' + selected.value[index].label
  draft.value.splice(index, 1)
  focusRow(Math.min(index, draft.value.length - 1))
}
function move(from: number, to: number) {
  if (locked.value || from === to || !draft.value[to]) return
  const [id] = draft.value.splice(from, 1)
  draft.value.splice(to, 0, id)
  notice.value = selected.value[to].label + '已移至第 ' + (to + 1) + ' 项'
  focusRow(to)
}

// Preview on the original rows so that the handle keeps pointer capture.
// Commit only on pointerup. Holding at either edge keeps the menu scrolling.
function drag(event: PointerEvent, from: number) {
  if (!event.isPrimary || event.button !== 0 || locked.value || draft.value.length < 2) return
  const handle = event.currentTarget as HTMLElement
  const body = handle.closest<HTMLElement>('.session-menu-body')
  if (!body || !list.value || !footer.value) return
  const container = list.value
  const bar = footer.value
  const rows = [...container.children] as HTMLElement[]
  const pitch = rows[1].offsetTop - rows[0].offsetTop
  if (!pitch) return
  const { pointerId, clientY } = event
  try {
    handle.setPointerCapture(pointerId)
    if (!handle.hasPointerCapture(pointerId)) return
  } catch {
    return
  }
  handle.focus({ preventScroll: true })
  const controller = new AbortController()
  const options = { signal: controller.signal }
  const scroll = body.scrollTop
  let y = clientY
  let frame = 0
  const position = () => {
    const delta = y - clientY + body.scrollTop - scroll
    const offset = Math.max(-from * pitch, Math.min((rows.length - from - 1) * pitch, delta))
    const to = from + Math.round(offset / pitch)
    rows.forEach((row, i) => {
      const dy = i === from ? offset : i > from && i <= to ? -pitch : i < from && i >= to ? pitch : 0
      row.style.transform = dy ? `translateY(${dy}px)` : ''
    })
    return to
  }
  const tick = () => {
    const top = body.getBoundingClientRect().top
    const bottom = bar.getBoundingClientRect().top
    const edge = Math.min(36, (bottom - top) / 4)
    const bounds = container.getBoundingClientRect()
    if (y < top + edge && bounds.top < top) body.scrollTop -= 8
    else if (y > bottom - edge && bounds.bottom > bottom) body.scrollTop += 8
    position()
    frame = requestAnimationFrame(tick)
  }
  function finish(end?: PointerEvent) {
    if (end && end.pointerId !== pointerId) return
    controller.abort()
    cancelAnimationFrame(frame)
    cancelDrag.value = undefined
    const to = frame && end?.type === 'pointerup' ? position() : from
    rows[from].classList.remove('dragging')
    for (const row of rows) row.style.removeProperty('transform')
    if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId)
    move(from, to)
  }
  cancelDrag.value = () => finish()
  window.addEventListener('blur', cancelDrag.value, options)
  document.addEventListener('visibilitychange', cancelDrag.value, options)
  handle.addEventListener(
    'pointermove',
    (e) => {
      if (e.pointerId !== pointerId) return
      y = e.clientY
      if (!frame && Math.abs(y - clientY) >= 3) {
        rows[from].classList.add('dragging')
        tick()
      }
    },
    options,
  )
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'] as const)
    handle.addEventListener(type, finish, options)
}
watch(
  () => props.saving,
  () => cancelDrag.value?.(),
)
onBeforeUnmount(() => cancelDrag.value?.())
</script>

<template>
  <div
    class="session-menu-editor"
    @touchstart.stop
    @keydown.esc.stop.prevent="cancelDrag ? cancelDrag() : !saving && emit('cancel')"
  >
    <section v-if="!orderOnly" aria-label="全部操作">
      <h3 ref="heading" tabindex="-1">全部操作</h3>
      <p class="small muted">点按添加，常用操作仅在适用的会话中显示。</p>
      <div class="catalog">
        <button
          v-for="item in catalog"
          :key="item.id"
          type="button"
          :aria-label="'添加' + item.label"
          :aria-disabled="draft.includes(item.id)"
          :disabled="locked"
          @click="add(item.id, item.label)"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
          <span>{{ item.label }}</span>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path :d="draft.includes(item.id) ? 'M4 12l5 5L20 6' : 'M5 12h14M12 5v14'" />
          </svg>
        </button>
      </div>
    </section>
    <section :aria-label="area">
      <h3 v-if="orderOnly" ref="heading" tabindex="-1">全部操作</h3>
      <h3 v-else>
        常用操作 <span class="muted">{{ draft.length }}</span>
      </h3>
      <p class="small muted">
        {{ draft.length ? '拖动手柄或点箭头调整顺序。' : '还没有常用操作，请从上方添加。' }}
      </p>
      <ol ref="list">
        <li v-for="(item, i) in selected" :key="item.id" :data-action="item.id">
          <button
            class="grip"
            type="button"
            :disabled="saving"
            :aria-label="'排序' + item.label"
            aria-keyshortcuts="ArrowUp ArrowDown"
            title="拖动排序，也可使用上下方向键"
            @pointerdown.prevent="drag($event, i)"
            @contextmenu.prevent
            @keydown.up.prevent.stop="move(i, i - 1)"
            @keydown.down.prevent.stop="move(i, i + 1)"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
          </button>
          <span>{{ item.label }}</span>
          <button
            v-for="step in [-1, 1]"
            :key="step"
            type="button"
            :disabled="locked || !draft[i + step]"
            :aria-label="(step < 0 ? '上移' : '下移') + item.label"
            @click="move(i, i + step)"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path :d="step < 0 ? 'M5 15l7-7 7 7' : 'M5 9l7 7 7-7'" />
            </svg>
          </button>
          <button
            v-if="!orderOnly"
            type="button"
            class="remove"
            :aria-label="'移除' + item.label"
            :disabled="locked"
            @click="remove(i)"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14" /></svg>
          </button>
        </li>
      </ol>
    </section>
    <span class="announcement" role="status">{{ notice }}</span>
    <footer ref="footer">
      <p v-if="conflict || error" role="alert" class="error small">
        {{ conflict ? area + '已在其他页面更改，草稿已保留。请取消后重新打开。' : error }}
      </p>
      <button class="outline" type="button" :disabled="locked" @click="restore">恢复默认</button>
      <button class="outline" type="button" :disabled="locked" @click="emit('cancel')">取消</button>
      <button class="primary" type="button" :disabled="locked || conflict" @click="emit('save', [...draft])">
        {{ saving ? '保存中…' : '保存' }}
      </button>
    </footer>
  </div>
</template>

<style scoped>
.session-menu-editor {
  font-size: 13px;
}
h3 {
  font-size: 14px;
}
section + section {
  margin-top: 12px;
  border-top: 1px solid var(--border);
  padding-top: 10px;
}
button {
  min-height: 44px;
  padding: 3px;
  font-size: 13px;
  scroll-margin-block: 6px 64px;
}
.session-menu-editor:has(footer p) section button {
  scroll-margin-block-end: calc(70px + 12dvh);
}
.catalog,
ol,
footer {
  display: grid;
  gap: 5px;
  margin-top: 6px;
}
.catalog {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.catalog button,
li {
  display: flex;
  align-items: center;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 8px;
  line-height: 1.35;
}
.catalog button {
  gap: 4px;
  padding-inline: 6px;
  text-align: left;
}
.catalog [aria-disabled='true'] {
  background: var(--accent-bg);
  cursor: default;
}
button span,
li span {
  flex: 1;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
svg {
  flex: none;
  width: 17px;
  height: 17px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.catalog svg,
li button {
  color: var(--chat-link);
}
ol {
  grid-auto-rows: 1fr;
  overflow-anchor: none;
  padding: 0;
  margin-bottom: 0;
}
li button {
  flex: 0 0 44px;
  display: grid;
  place-items: center;
}
li .remove {
  color: var(--danger);
}
.grip {
  touch-action: none;
  cursor: grab;
  user-select: none;
  -webkit-touch-callout: none;
}
.dragging {
  z-index: 1;
  border-color: var(--accent);
  box-shadow: var(--shadow-popup);
}
.dragging .grip {
  cursor: grabbing;
}
footer {
  position: sticky;
  bottom: 0;
  z-index: 2;
  background: var(--dialog-bg);
  grid-template-columns: 1.2fr 1fr 1fr;
  border-top: 1px solid var(--border);
  padding-top: 7px;
}
footer p {
  grid-column: 1/-1;
  margin: 0;
  padding: 5px 8px;
  overflow-wrap: anywhere;
  max-height: 12dvh;
  overflow-y: auto;
}
.announcement {
  position: absolute;
  width: 1px;
  height: 1px;
  clip-path: inset(50%);
  overflow: hidden;
}
</style>
