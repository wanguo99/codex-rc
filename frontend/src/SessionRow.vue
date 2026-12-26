<script setup lang="ts">
import { rowDrag, type DragSlot } from './rowDrag'
import { computed, nextTick, ref, useId } from 'vue'
import type { ThreadSummary } from './types'
import type { SessionStatusTone } from './domain/sessionStatus'
import SessionStatusDot from './SessionStatusDot.vue'
import SessionClock from './SessionClock.vue'
import MoreDots from './MoreDots.vue'
import type { QuickLifecycleAction } from './domain/lifecycle'
type QuickAction = { disabled: boolean }
const props = defineProps<{
  searchExcerpt?: string
  thread: ThreadSummary
  attention: boolean
  inputClock?: number
  statusTone: SessionStatusTone
  selected: boolean
  batch?: { checked: boolean; disabled: boolean }
  muted?: boolean
  hidePreview?: boolean
  muteBusy?: boolean
  pinned: boolean
  quickActions?: {
    open: boolean
    pin?: QuickAction
    rename?: QuickAction
    delete?: QuickAction
  }
  actionsLabel?: string
  unread: boolean
  initials: string
  device: string
  statusText: string
  terminalState?: { text: string; refreshable: boolean; busy: boolean }
  scopedKey?: string
  reorderable: boolean
  dragging: boolean
}>()
const emit = defineEmits<{
  select: []
  refreshTerminal: []
  batchToggle: [checked: boolean]
  quick: [MouseEvent]
  dragStart: [PointerEvent]
  dragMove: [PointerEvent, DragSlot]
  dragEnd: [PointerEvent]
  dragCancel: [PointerEvent]
  reorder: [number]
  actionsChange: [boolean]
  clockVisible: [boolean]
  mute: []
  pin: []
  manage: [QuickLifecycleAction, HTMLElement | null]
}>()

const actionsId = useId()
const actionsButton = ref<HTMLButtonElement | null>(null)
const description = computed(() =>
  [props.pinned && '已置顶', props.reorderable && !props.batch && '拖动排序，也可使用上下方向键']
    .filter(Boolean)
    .join('。'),
)
const metadata = computed(() => [props.statusText, props.device].filter(Boolean).join(' · '))
const actionCount = computed(
  () =>
    Number(!!props.quickActions?.pin) +
    Number(props.muted !== undefined) +
    Number(!!props.quickActions?.rename) +
    Number(!!props.quickActions?.delete),
)
function clickRow() {
  if (props.quickActions?.open) {
    emit('actionsChange', false)
    return
  }
  if (props.batch) {
    if (!props.batch.disabled) emit('batchToggle', !props.batch.checked)
  } else emit('select')
}
function closeActions(restore = false) {
  if (!props.quickActions?.open) return
  emit('actionsChange', false)
  if (restore) void nextTick(() => actionsButton.value?.focus({ preventScroll: true }))
}
function toggleMute() {
  closeActions(true)
  emit('mute')
}
function pin() {
  const actions = props.quickActions
  if (!actions?.open || !actions.pin || actions.pin.disabled) return
  closeActions(true)
  emit('pin')
}
function manage(kind: QuickLifecycleAction) {
  const actions = props.quickActions
  if (!actions?.open || !actions[kind] || actions[kind].disabled) return
  actionsButton.value?.focus({ preventScroll: true })
  closeActions()
  emit('manage', kind, actionsButton.value)
}
function armDrag(event: PointerEvent) {
  if (!props.reorderable || props.batch || props.quickActions?.open) return
  rowDrag(
    event,
    (e) => emit('dragStart', e),
    (e, slot) => emit('dragMove', e, slot),
    (e, cancel) => (cancel ? emit('dragCancel', e) : emit('dragEnd', e)),
  )
}
function reorderKey(event: KeyboardEvent, direction: number) {
  if (!props.reorderable || props.batch || props.quickActions?.open) return
  event.preventDefault()
  event.stopPropagation()
  emit('reorder', direction)
}
function quickClick(event: MouseEvent) {
  closeActions()
  emit('quick', event)
}
function escapeActions(event: KeyboardEvent) {
  if (!props.quickActions?.open) return
  event.preventDefault()
  event.stopPropagation()
  closeActions(true)
}
</script>
<template>
  <div
    class="thread-entry"
    :data-thread-id="thread.id"
    :data-session-key="scopedKey"
    @keydown.esc="escapeActions"
    :class="{
      selected,
      pinned,
      'batch-selecting': !!batch,
      'batch-selected': batch?.checked,
      'session-dragging': dragging,
      'terminal-row': !!terminalState && !batch,
      'quick-actions-open': quickActions?.open,
    }"
  >
    <label v-if="batch" class="batch-row-check">
      <input
        type="checkbox"
        :aria-label="'选择会话 ' + thread.title"
        :checked="batch.checked"
        :disabled="batch.disabled"
        @change="emit('batchToggle', ($event.target as HTMLInputElement).checked)"
      />
    </label>
    <button
      class="thread-row"
      :class="{ selected, 'row-reorderable': reorderable && !batch }"
      :title="pinned ? '已置顶' : undefined"
      :aria-description="description || undefined"
      @pointerdown="armDrag"
      @keydown.up="reorderKey($event, -1)"
      @keydown.down="reorderKey($event, 1)"
      @dragstart.prevent
      :aria-current="selected ? 'true' : undefined"
      :aria-pressed="batch?.checked"
      :aria-disabled="batch?.disabled || undefined"
      @click="clickRow"
    >
      <span class="avatar" :class="{ 'avatar-attention': attention }">
        {{ initials }}<SessionStatusDot class="avatar-status session-avatar-status" :tone="statusTone" />
      </span>
      <span class="thread-text"
        ><span class="thread-title session-title-line"
          ><span class="session-title-text" :title="thread.title">{{ thread.title }}</span
          ><i v-if="muted" class="bell" role="img" aria-label="已勿扰" title="已勿扰" /> </span
        ><span class="thread-meta" :title="metadata">{{ metadata }}</span
        ><span v-if="searchExcerpt" class="thread-preview">消息：{{ searchExcerpt }}</span
        ><span v-else-if="!hidePreview && thread.lastMessage?.preview" class="thread-preview"
          >{{ thread.lastMessage.role === 'user' ? '你：' : '' }}{{ thread.lastMessage.preview }}</span
        ></span
      >
      <span class="row-end"
        ><SessionClock
          :time="inputClock ?? thread.lastMessageAt"
          :kind="
            inputClock === undefined
              ? '最后消息'
              : inputClock && inputClock === thread.lastInputAt
                ? '最后输入'
                : '输入排序参考'
          "
          @visible="emit('clockVisible', $event)" />
        <span class="row-badges"
          ><span v-if="unread" class="unread-dot" aria-label="未读消息"></span
          ><span v-if="attention" class="red-dot big" aria-label="等待交互"></span></span
      ></span>
    </button>
    <button
      v-if="terminalState && !batch"
      type="button"
      class="terminal-summary"
      :disabled="!terminalState.refreshable || terminalState.busy || quickActions?.open"
      :title="terminalState.text"
      :aria-label="
        terminalState.refreshable
          ? '刷新终端状态 ' + thread.title + '，' + terminalState.text
          : terminalState.text
      "
      @click.stop="emit('refreshTerminal')"
    >
      <span v-if="terminalState.refreshable" aria-hidden="true">↻</span>
      {{ terminalState.busy ? '正在核对终端…' : terminalState.text }}
    </button>
    <div class="row-tools">
      <button
        v-if="attention"
        class="quick-key"
        title="不进入会话，快捷处理交互"
        :aria-label="'快捷处理 ' + thread.title"
        @click="quickClick"
      >
        ↵</button
      ><button
        v-if="quickActions && !batch"
        ref="actionsButton"
        type="button"
        class="row-more"
        :title="quickActions.open ? '收起会话快捷操作' : '展开会话快捷操作'"
        :aria-expanded="quickActions.open"
        :aria-controls="quickActions.open ? actionsId : undefined"
        :aria-label="actionsLabel ?? '快捷操作 ' + thread.title"
        @click="emit('actionsChange', !quickActions.open)"
      >
        <MoreDots />
      </button>
      <div
        v-if="quickActions?.open"
        :id="actionsId"
        class="row-quick-actions"
        role="group"
        aria-label="会话快捷功能"
      >
        <button
          v-if="quickActions.pin"
          type="button"
          class="quick-pin"
          :disabled="quickActions.pin.disabled"
          @click="pin"
        >
          {{ pinned ? '取消置顶' : '置顶' }}
        </button>
        <button
          v-if="muted !== undefined"
          type="button"
          class="quick-mute"
          :disabled="muteBusy"
          @click="toggleMute"
        >
          {{ muted ? '取消勿扰' : '勿扰' }}
        </button>
        <button
          v-if="quickActions.rename"
          type="button"
          class="quick-rename"
          :disabled="quickActions.rename.disabled"
          @click="manage('rename')"
        >
          重命名
        </button>
        <button
          v-if="quickActions.delete"
          type="button"
          class="quick-delete"
          :disabled="quickActions.delete.disabled"
          :title="quickActions.delete.disabled ? '当前状态或连接不允许删除' : '永久删除会话（需确认）'"
          @click="manage('delete')"
        >
          删除
        </button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.quick-actions-open {
  overflow: hidden;
  container-type: inline-size;
  --quick-action-count: v-bind(actionCount);
  --quick-panel-width: min(calc(58px * var(--quick-action-count)), calc(100cqw - 40px));
}
.quick-actions-open .thread-row {
  transform: translateX(calc(-1 * var(--quick-panel-width)));
}
.terminal-row .row-tools {
  grid-column: 2;
  grid-row: 1 / span 2;
}
.terminal-row .thread-row {
  padding-bottom: 0;
  min-height: 56px;
}
.terminal-summary {
  grid-column: 1;
  grid-row: 2;
  justify-self: start;
  margin: 0 4px 4px 50px;
  padding: 3px;
  border: 0;
  border-radius: 5px;
  min-height: 30px;
  color: var(--muted);
  background: none;
  font-size: 11px;
  line-height: 1.4;
  text-align: left;
  touch-action: pan-y;
}
.terminal-summary:not(:disabled):hover {
  background: var(--accent-bg);
}
.terminal-summary span {
  color: var(--accent);
  font-size: 14px;
}
.quick-actions-open .terminal-summary {
  visibility: hidden;
}
.row-tools {
  position: relative;
}
.row-quick-actions {
  position: absolute;
  right: 100%;
  inset-block: 0;
  width: var(--quick-panel-width);
  display: grid;
  grid-template-columns: repeat(var(--quick-action-count), minmax(0, 1fr));
  z-index: 1;
}
.row-quick-actions button {
  padding: 3px;
  border: 0;
  border-radius: 0;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  white-space: normal;
  text-align: center;
  text-wrap: balance;
  overflow-wrap: anywhere;
  line-height: 1.15;
  min-width: 0;
}
.quick-pin {
  background: #3365a2;
}
.quick-mute {
  background: #7151a3;
}
.bell {
  position: relative;
  display: inline-block;
  flex: none;
  width: 16px;
  height: 16px;
}
.bell::before,
.bell::after {
  content: '';
  position: absolute;
  inset: 0;
  background: currentColor;
}
.bell::before {
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='none' stroke='black' stroke-width='2' d='M5 10a7 7 0 0 1 14 0v5l2 3H3l2-3zM10 21h4'/%3E%3C/svg%3E")
    center/contain no-repeat;
}
.bell::after {
  inset: 7px -1px;
  transform: rotate(45deg);
}
.session-title-line .bell {
  color: var(--muted);
}
.quick-rename {
  background: #566579;
}
.quick-delete {
  background: #b82435;
}
.row-quick-actions button:disabled {
  opacity: 0.55;
}
</style>
