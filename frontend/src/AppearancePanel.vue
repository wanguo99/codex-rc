<script setup lang="ts">
import { ref } from 'vue'
import { sshTerminalEnabled } from './adapters/deployment'
import { CHAT_MARGIN, defaults, STATUS_FIELDS, type Appearance, type StatusField } from './appearance'
const props = defineProps<{ appearance: Appearance }>()
const emit = defineEmits<{ save: [Appearance] }>()
const value = ref<Appearance>({ ...props.appearance, statusFields: [...props.appearance.statusFields] })
const labels: Record<StatusField, string> = {
  model: '模型与推理强度',
  git: 'Git 分支',
  context: '上下文',
  quota: '账户额度',
  connection: '连接状态',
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
    <details class="appearance-group" open>
      <summary>主题与布局</summary>
      <label class="appearance-control">
        主题
        <select v-model="value.theme" aria-label="主题">
          <option value="system">跟随系统</option>
          <option value="light">浅色（备用）</option>
          <option value="dark">深色（默认）</option>
        </select>
      </label>
      <label class="appearance-control">
        桌面聊天区左右页边距 · {{ value.chatMargin }}px
        <input
          v-model.number="value.chatMargin"
          type="range"
          :min="CHAT_MARGIN.min"
          :max="CHAT_MARGIN.max"
          step="4"
          aria-label="桌面聊天区左右页边距"
        />
      </label>
    </details>
    <details class="appearance-group">
      <summary>阅读与交互</summary>
      <label class="appearance-control">
        待处理交互
        <select v-model="value.autoInteractionPopup" aria-label="待处理交互">
          <option :value="true">全局前置（默认）</option>
          <option :value="false">会话内</option>
        </select>
      </label>
      <p class="muted small">
        全局前置可在当前页面处理其他会话的请求，输入焦点保持不变。选择会话内后，打开对应会话或从列表进入处理。
      </p>
      <label class="appearance-checkbox">
        <input v-model="value.renderAllMessages" type="checkbox" />
        完整渲染已加载消息（辅助阅读）
      </label>
    </details>
    <details v-if="sshTerminalEnabled" class="appearance-group">
      <summary>终端</summary>
      <label class="paste-setting">
        终端粘贴前确认
        <input v-model="value.confirmTerminalPaste" type="checkbox" role="switch" />
      </label>
      <label class="paste-setting">
        粘贴后自动回车
        <input v-model="value.terminalPasteEnter" type="checkbox" role="switch" />
      </label>
      <p class="muted small">
        仅影响终端「粘贴」按钮。{{
          !value.confirmTerminalPaste && value.terminalPasteEnter
            ? '当前点击即粘贴并执行命令。'
            : '已有末尾换行时不重复回车。关闭自动回车仍会保留原文中的换行。'
        }}
      </p>
    </details>
    <details class="appearance-group">
      <summary>状态栏 · 显示与排序</summary>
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
    </details>
    <div class="appearance-actions">
      <button class="outline" @click="value = defaults()">恢复默认</button>
      <button class="primary" @click="emit('save', value)">保存设置</button>
    </div>
  </div>
</template>

<style scoped>
.appearance-form {
  display: grid;
  gap: 12px;
}
.appearance-group {
  padding: 0 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface);
}
summary {
  cursor: pointer;
  padding: 14px 16px;
  margin: 0 -16px;
  font-size: 15px;
  font-weight: 650;
}
.appearance-group > :not(summary) {
  margin: 0 0 12px;
}
.appearance-control {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(180px, 42%);
  align-items: center;
  gap: 10px;
}
.appearance-control select {
  width: 100%;
  min-width: 0;
  padding: 8px;
  border: 1px solid var(--field-border);
  border-radius: 7px;
  background: var(--field-bg);
  color: var(--field-text);
}
.paste-setting {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  min-height: 38px;
  cursor: pointer;
}
.paste-setting input {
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
.paste-setting input::before {
  content: '';
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: currentColor;
}
.paste-setting input:checked {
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
.appearance-actions {
  position: sticky;
  bottom: -20px;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 0 14px;
  border-top: 1px solid var(--border);
  background: var(--panel);
}
@media (max-width: 760px) {
  .appearance-actions {
    bottom: -12px;
  }
}
@media (max-width: 540px) {
  .appearance-control {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
