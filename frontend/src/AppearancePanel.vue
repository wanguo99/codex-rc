<script setup lang="ts">
import { ref } from 'vue'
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
    <section class="appearance-group" aria-labelledby="appearance-layout">
      <h3 id="appearance-layout">主题与布局</h3>
      <label class="appearance-control">
        主题
        <select v-model="value.theme" aria-label="主题">
          <option value="system">跟随系统</option>
          <option value="light">浅色（备用）</option>
          <option value="dark">深色（默认）</option>
        </select>
      </label>
      <div class="theme-previews" aria-hidden="true">
        <div class="theme-preview theme-preview-light">
          <span class="theme-preview-rail"><i></i><i></i><i></i></span>
          <span class="theme-preview-pane"><strong>浅色（备用）</strong><i></i><i></i><span></span></span>
        </div>
        <div class="theme-preview theme-preview-dark">
          <span class="theme-preview-rail"><i></i><i></i><i></i></span>
          <span class="theme-preview-pane"><strong>深色（默认）</strong><i></i><i></i><span></span></span>
        </div>
      </div>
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
    </section>
    <section class="appearance-group" aria-labelledby="appearance-reading">
      <h3 id="appearance-reading">阅读与交互</h3>
      <label class="appearance-control">
        待处理交互
        <select v-model="value.autoInteractionPopup" aria-label="待处理交互">
          <option :value="true">独立交互区（默认）</option>
          <option :value="false">在会话内处理</option>
        </select>
      </label>
      <p class="muted small">独立交互区不会抢占焦点；关闭后仍可在会话列表直接处理。</p>
      <label class="appearance-control">
        默认阅读模式
        <select v-model="value.readingMode" aria-label="默认阅读模式">
          <option value="text">文字优先（默认）</option>
          <option value="summary">文字和执行摘要</option>
          <option value="manual">手动查看执行详情</option>
        </select>
      </label>
      <label class="appearance-checkbox">
        <input v-model="value.renderAllMessages" type="checkbox" />
        完整渲染已加载消息（辅助阅读）
      </label>
    </section>
    <section class="appearance-group" aria-labelledby="appearance-status">
      <h3 id="appearance-status">状态栏 · 显示与排序</h3>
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
    <div class="appearance-actions">
      <button class="outline" @click="value = defaults()">恢复默认</button>
      <button class="primary" @click="emit('save', value)">保存设置</button>
    </div>
  </div>
</template>

<style scoped>
.appearance-form,
.appearance-group {
  display: grid;
  gap: 12px;
}
.appearance-group {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface);
}
.appearance-group h3 {
  margin: 0;
  font-size: 15px;
}
.appearance-group p {
  margin: 0;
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
.theme-previews {
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.theme-preview {
  --preview-surface: #f5fbff;
  --preview-accent: #3ef4ff;
  --preview-text: #07121b;
  --preview-rail: #e7f0f6;
  --preview-rail-icon: #1b5968;
  display: flex;
  min-width: 0;
  height: 76px;
  border: 1px solid var(--border);
  border-radius: 7px;
  overflow: hidden;
  background: var(--preview-surface);
  color: var(--preview-text);
}
.theme-preview-dark {
  --preview-surface: #03070d;
  --preview-accent: #3ef4ff;
  --preview-text: #f4fbff;
  --preview-rail: #030a11;
  --preview-rail-icon: #3ef4ff;
}
.theme-preview-rail {
  display: grid;
  align-content: center;
  gap: 6px;
  width: 25px;
  flex: none;
  padding: 5px;
  background: var(--preview-rail);
}
.theme-preview-rail i {
  height: 8px;
  background: var(--preview-rail-icon);
  border-radius: 2px;
  opacity: 0.65;
}
.theme-preview-pane {
  display: grid;
  align-content: center;
  gap: 5px;
  padding: 8px;
  min-width: 0;
  flex: 1;
  font-size: 11px;
}
.theme-preview-pane strong {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.theme-preview-pane i {
  height: 4px;
  width: 80%;
  background: var(--preview-accent);
  opacity: 0.35;
  border-radius: 2px;
}
.theme-preview-pane i:nth-of-type(2) {
  width: 55%;
}
.theme-preview-pane span {
  height: 10px;
  width: 32%;
  border-radius: 3px;
  background: var(--preview-accent);
  justify-self: end;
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
