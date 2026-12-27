<script setup lang="ts">
import type { NotificationPort } from '../../ports/notifications'
import { watch, ref, useId, nextTick, defineAsyncComponent } from 'vue'

import { restoreLostFocus } from '../../shared/accessibility/dialogFocus'
import { useTerminalEnabled } from '../../shared/browser/deployment'
import { CHAT_WIDTH, defaults, STATUS_FIELDS, type Appearance, type StatusField } from '../../appearance'
import type { useServiceUpdates } from './useServiceUpdates'
import ProjectFeedback from './ProjectFeedback.vue'
import { version } from '../../../package.json'
import UpdatePolicy from './UpdatePolicy.vue'
const props = defineProps<{
  notifications: NotificationPort
  save: (value: Appearance) => Promise<boolean>
  exceptionTitle: (scope: { target: string; threadId: string }) => string
  saving: boolean
  appearance: Appearance
  updates?: ReturnType<typeof useServiceUpdates>
}>()
const NotificationPanel = defineAsyncComponent(() => import('./NotificationPanel.vue'))
const kinds = { approval: '待审批', question: '待回答', complete: '任务完成', failure: '执行异常' }
const chatLabels: Record<Appearance['chatButtons'][number], string> = {
  plan: '工作计划按钮',
  terminal: 'SSH 终端按钮',
  planMode: 'Plan 模式开关',
}
const categories = {
  外观: 'M4 4h16v16H4zM4 10h16M10 10v10',
  交互: 'M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2ZM8 9h8M8 13h5',
  终端: 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM7 9l3 3-3 3M13 15h4',
  状态: 'M4 19v-5M10 19V5M16 19V9M22 19V3',
  通知: 'M5 10a7 7 0 0 1 14 0v5l2 3H3l2-3zM10 21h4',
  更新: 'M20 10a8 8 0 0 0-14-3L4 10m0-6v6h6M4 14a8 8 0 0 0 14 3l2-3m0 6v-6h-6',
}
const sshTerminalEnabled = useTerminalEnabled()
const tabs = (Object.keys(categories) as (keyof typeof categories)[]).filter(
  (tab) => tab !== '终端' || sshTerminalEnabled,
)
const active = ref('外观')
const id = useId()
function navigate(e: KeyboardEvent, i: number) {
  const count = tabs.length
  const index = (
    { ArrowUp: (i + count - 1) % count, ArrowDown: (i + 1) % count, Home: 0, End: count - 1 } as Record<
      string,
      number
    >
  )[e.key]
  if (index === undefined) return
  e.preventDefault()
  active.value = tabs[index]
  void nextTick(() => document.getElementById(id + active.value)?.focus())
}
const value = ref<Appearance>({ ...props.appearance, statusFields: [...props.appearance.statusFields] })
const saved = ref(false)
watch(saved, (visible, _, cleanup) => {
  if (!visible) return
  const timer = window.setTimeout(() => (saved.value = false), 2500)
  cleanup(() => clearTimeout(timer))
})
let edits = 0
watch(
  value,
  () => {
    edits++
    saved.value = false
  },
  { deep: true, flush: 'sync' },
)
async function saveSettings(event: MouseEvent) {
  const button = event.currentTarget as HTMLButtonElement
  saved.value = false
  const revision = edits
  try {
    saved.value = (await props.save(value.value)) && revision === edits
  } finally {
    // Disabling a focused native button can leave focus on the document.
    // Wait for Vue to re-enable the same control before restoring it.
    await nextTick()
    restoreLostFocus(button)
  }
}
const labels: Record<StatusField, string> = {
  model: '模型',
  effort: '推理强度',
  permission: '权限',
  resetTime: '重置时间',
  resetCountdown: '重置倒计时',
  git: 'Git 分支',
  context: '上下文',
  quota: '账户额度',
  connection: '连接状态',
}
function editWidth(event: Event) {
  const field = event.target as HTMLInputElement
  if (field.value && field.validity.valid) value.value.chatWidth = field.valueAsNumber
}
function toggle(key: StatusField) {
  value.value.statusFields = value.value.statusFields.includes(key)
    ? value.value.statusFields.filter((x) => x !== key)
    : [...value.value.statusFields, key]
}
function move(key: StatusField, delta: number) {
  const arr = [...value.value.statusFields],
    i = arr.indexOf(key),
    j = i + delta
  if (i < 0 || j < 0 || j >= arr.length) return
  ;[arr[i], arr[j]] = [arr[j], arr[i]]
  value.value.statusFields = arr
}
</script>
<template>
  <div class="appearance-form">
    <div class="settings-tabs" role="tablist" aria-orientation="vertical" aria-label="系统设置分类">
      <button
        v-for="(tab, i) in tabs"
        :key="tab"
        role="tab"
        :id="id + tab"
        :title="tab"
        :aria-selected="active === tab"
        :aria-controls="id + 'panel' + tab"
        :tabindex="active === tab ? 0 : -1"
        @click="active = tab"
        @keydown="navigate($event, i)"
      >
        <svg
          aria-hidden="true"
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linejoin="round"
          stroke-linecap="round"
        >
          <path :d="categories[tab]" />
        </svg>
        <span>{{ tab }}</span>
      </button>
    </div>
    <section
      v-show="active === '外观'"
      role="tabpanel"
      :id="id + 'panel外观'"
      :aria-labelledby="id + '外观'"
      class="appearance-group"
    >
      <label class="appearance-control">
        主题
        <select v-model="value.theme" aria-label="主题">
          <option value="system">跟随系统</option>
          <option value="light">浅色（备用）</option>
          <option value="dark">深色（默认）</option>
        </select>
      </label>
      <div class="appearance-control">
        <label :for="id + 'width'">桌面正文宽度</label>
        <div class="width-fields">
          <input
            :id="id + 'width'"
            v-model.number="value.chatWidth"
            type="range"
            :min="CHAT_WIDTH.min"
            :max="CHAT_WIDTH.max"
          />
          <input
            type="number"
            inputmode="numeric"
            aria-label="正文宽度百分比"
            :min="CHAT_WIDTH.min"
            :max="CHAT_WIDTH.max"
            :value="value.chatWidth"
            @input="editWidth"
            @blur="($event.target as HTMLInputElement).value = String(value.chatWidth)"
          />
          %
        </div>
      </div>
    </section>
    <section
      v-show="active === '交互'"
      role="tabpanel"
      :id="id + 'panel交互'"
      :aria-labelledby="id + '交互'"
      class="appearance-group"
    >
      <label class="appearance-control">
        待处理交互
        <select v-model="value.autoInteractionPopup" aria-label="待处理交互">
          <option :value="true">全局前置（默认）</option>
          <option :value="false">会话内</option>
        </select>
      </label>
      <details>
        <summary>管理勿扰会话（{{ value.mutedSessions.length }}）</summary>
        <p class="small">勿扰期间正常收消息，隐藏未读、交互提醒和系统推送。取消勿扰后可处理待办。</p>
        <div class="appearance-control" v-for="(scope, i) in value.mutedSessions" :key="i">
          <span style="overflow-wrap: anywhere">{{ exceptionTitle(scope) }}</span>
          <button
            class="outline"
            @click="value.mutedSessions = value.mutedSessions.filter((x) => x !== scope)"
          >
            取消勿扰
          </button>
        </div>
      </details>
      <label class="appearance-checkbox">
        <input v-model="value.syncReading" type="checkbox" role="switch" />
        跨设备同步阅读进度
      </label>
      <label class="appearance-checkbox">
        <input v-model="value.renderAllMessages" type="checkbox" />
        完整渲染已加载消息（辅助阅读）
      </label>
      <label class="appearance-control">
        手机会话左滑
        <select v-model="value.chatSwipeLeft" aria-label="手机会话左滑">
          <option value="plan">工作计划</option>
          <option value="menu">会话菜单</option>
        </select>
      </label>
      <strong>会话中显示</strong>
      <label
        v-for="(label, key) in chatLabels"
        v-show="key !== 'terminal' || sshTerminalEnabled"
        :key="key"
        class="switch-row"
      >
        {{ label }}
        <input type="checkbox" role="switch" v-model="value.chatButtons" :value="key" />
      </label>
    </section>
    <section
      v-show="active === '终端'"
      role="tabpanel"
      :id="id + 'panel终端'"
      :aria-labelledby="id + '终端'"
      class="appearance-group"
      v-if="sshTerminalEnabled"
    >
      <label class="switch-row">
        系统粘贴前提示
        <input v-model="value.confirmSystemPaste" type="checkbox" role="switch" />
      </label>
      <p class="muted small">
        仅在系统粘贴或快捷键粘贴含换行或控制字符的内容时提示。关闭后可能直接执行命令。
      </p>
      <label class="switch-row">
        粘贴后自动回车
        <input v-model="value.terminalPasteEnter" type="checkbox" role="switch" />
      </label>
      <p class="muted small">
        仅影响终端「粘贴」按钮。{{
          value.terminalPasteEnter
            ? '当前点击即粘贴并执行命令。'
            : '已有末尾换行时不重复回车。关闭自动回车仍会保留原文中的换行。'
        }}
      </p>
    </section>
    <section
      v-show="active === '状态'"
      role="tabpanel"
      :id="id + 'panel状态'"
      :aria-labelledby="id + '状态'"
      class="appearance-group"
    >
      <div
        v-for="key in [
          ...value.statusFields,
          ...STATUS_FIELDS.filter((x) => !value.statusFields.includes(x)),
        ]"
        :key="key"
        class="status-preference"
      >
        <label class="appearance-checkbox">
          <input type="checkbox" :checked="value.statusFields.includes(key)" @change="toggle(key)" />
          {{ labels[key] }}
        </label>
        <div v-if="value.statusFields.includes(key)">
          <button class="outline" :aria-label="'上移' + labels[key]" @click="move(key, -1)">↑</button>
          <button class="outline" :aria-label="'下移' + labels[key]" @click="move(key, 1)">↓</button>
        </div>
      </div>
    </section>
    <section
      v-if="active === '通知'"
      role="tabpanel"
      :id="id + 'panel通知'"
      :aria-labelledby="id + '通知'"
      class="appearance-group"
    >
      <NotificationPanel :port="notifications" />
      <p class="muted small">勿扰会话始终不推送。</p>
      <label class="appearance-checkbox"
        ><input
          type="checkbox"
          role="switch"
          v-model="value.pushFollowsPopup"
        />系统推送跟随交互弹窗范围</label
      >
      <strong>通知类型 · 账号同步</strong>
      <label v-for="(label, kind) in kinds" :key="kind" class="appearance-checkbox"
        ><input v-model="value.notifications" type="checkbox" :value="kind" />{{ label }}</label
      >
    </section>
    <section
      v-show="active === '更新'"
      role="tabpanel"
      :id="id + 'panel更新'"
      :aria-labelledby="id + '更新'"
      class="appearance-group"
    >
      <UpdatePolicy v-if="updates" :updates="updates"><ProjectFeedback /></UpdatePolicy>
      <template v-else>
        <p>当前版本 v{{ version }}</p>
        <ProjectFeedback />
      </template>
    </section>
    <div v-show="active !== '更新'" class="appearance-actions">
      <button class="outline" @click="value = defaults()">恢复默认</button>
      <span v-if="saved" role="status" class="toast">已保存</span>
      <button class="primary" :disabled="saving" @click="saveSettings">保存设置</button>
    </div>
  </div>
</template>

<style scoped>
.appearance-form {
  font-size: 14px;
  display: grid;
  grid-template-columns: clamp(106px, 17%, 122px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr) auto;
  height: 100%;
  min-height: 0;
}
.settings-tabs {
  grid-row: 1/-1;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 2px 9px 2px 0;
  border-right: 1px solid var(--border);
  overflow-y: auto;
  scrollbar-width: thin;
}
.settings-tabs button {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  flex: none;
  min-height: 44px;
  padding: 0 11px;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
  border: 1px solid color-mix(in srgb, var(--border) 60%, transparent);
  border-radius: 8px;
  background: transparent;
}
.settings-tabs svg {
  width: 16px;
  height: 16px;
}
.settings-tabs button:hover {
  border-color: var(--border);
  background: var(--surface-soft);
}
.settings-tabs button[aria-selected='true'] {
  border-color: color-mix(in srgb, var(--chat-link) 55%, var(--border));
  color: var(--chat-link);
  background: var(--accent-bg);
  font-weight: 650;
}
.settings-tabs button:focus-visible {
  outline-offset: -2px;
}
.appearance-group {
  grid-column: 2;
  grid-row: 1;
  min-width: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 4px 2px 2px 16px;
}
.appearance-group > :not(:last-child) {
  margin: 0 0 8px;
}
.appearance-control {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(180px, 42%);
  align-items: center;
  gap: 10px;
}
.width-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 68px auto;
  align-items: center;
  gap: 6px;
}
.width-fields input {
  min-width: 0;
}
.width-fields input[type='number'],
.appearance-control select {
  width: 100%;
  min-width: 0;
  padding: 8px;
  border: 1px solid var(--field-border);
  border-radius: 7px;
  background: var(--field-bg);
  color: var(--field-text);
}
.switch-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  min-height: 38px;
  cursor: pointer;
}
.switch-row input {
  appearance: none;
  display: flex;
  align-items: center;
  box-sizing: border-box;
  width: 38px;
  height: 22px;
  padding: 2px;
  border-radius: 20px;
  border: 1px solid var(--field-border);
  background: var(--field-bg);
  color: var(--field-text);
  cursor: pointer;
}
.switch-row input::before {
  content: '';
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: currentColor;
}
.switch-row input:checked {
  justify-content: flex-end;
  color: var(--panel);
  background: var(--chat-link);
}
.status-preference,
.appearance-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
}
.status-preference {
  justify-content: space-between;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}
.status-preference > div {
  display: flex;
  flex: none;
  gap: 4px;
}
.status-preference:first-child {
  padding-top: 0;
  border: 0;
}
.appearance-actions .toast {
  position: absolute;
  bottom: 100%;
  pointer-events: none;
}
.appearance-actions {
  position: relative;
  grid-column: 2;
  display: flex;
  justify-content: space-between;
  gap: 6px;
  padding-top: 8px;
  margin-left: 16px;
  border-top: 1px solid var(--border);
}
@media (max-width: 660px) {
  .appearance-form {
    grid-template-columns: 58px minmax(0, 1fr);
  }
  .settings-tabs {
    padding: 0 6px 0 0;
    gap: 4px;
  }
  .settings-tabs button {
    flex-direction: column;
    justify-content: center;
    padding: 0;
    gap: 4px;
    min-height: 50px;
    font-size: 11px;
  }
  .appearance-group {
    padding: 8px 2px 4px 12px;
    font-size: 13px;
  }
  .appearance-actions {
    margin-left: 12px;
  }
  .appearance-actions button {
    min-height: 44px;
    padding: 6px 10px;
    font-size: 13px;
  }
  .appearance-control {
    grid-template-columns: minmax(0, 1fr);
  }
  .appearance-control input {
    min-width: 0;
    width: 100%;
  }
  .status-preference button {
    min-width: 32px;
    min-height: 38px;
    padding: 4px;
  }
}
</style>
