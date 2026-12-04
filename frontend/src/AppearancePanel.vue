<script setup lang="ts">
import { ref } from 'vue'
import { defaults, STATUS_FIELDS, type Appearance, type StatusField } from './appearance'
import { useDialogFocus } from './dialogFocus'
const props = defineProps<{ appearance: Appearance }>()
const emit = defineEmits<{ close: []; save: [Appearance] }>()
const { dialog, trap } = useDialogFocus()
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
  <div class="modal-scrim" @click.self="emit('close')">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="界面设置"
      @keydown="trap"
      @keydown.esc.stop="emit('close')"
    >
      <header class="dialog-header">
        <div>
          <p class="eyebrow">APPEARANCE</p>
          <h2>界面设置</h2>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭界面设置" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body appearance-form">
        <label
          >主题<select v-model="value.theme" aria-label="主题">
            <option value="system">跟随系统</option>
            <option value="light">浅色</option>
            <option value="dark">深色</option>
          </select></label
        ><label
          >桌面会话列表宽度 · {{ value.width }}px<input
            type="range"
            min="276"
            max="480"
            step="12"
            v-model.number="value.width"
        /></label>
        <label class="status-preference"
          ><input v-model="value.renderAllMessages" type="checkbox" />完整渲染已加载消息（辅助阅读）</label
        >
        <label>
          待处理交互
          <select v-model="value.autoInteractionPopup" aria-label="待处理交互">
            <option :value="true">独立交互区（默认）</option>
            <option :value="false">在会话内处理</option>
          </select>
        </label>
        <p class="muted small">
          待处理请求自动在独立区域显示，不抢焦点、不切换会话；关闭后仍可在会话列表直接处理。
        </p>
        <label
          >默认阅读模式<select v-model="value.readingMode" aria-label="默认阅读模式">
            <option value="text">文字优先（默认）</option>
            <option value="summary">文字和执行摘要</option>
            <option value="manual">手动查看执行详情</option>
          </select></label
        >
        <h3>状态栏 · 显示与排序</h3>
        <div
          v-for="key in [
            ...value.statusFields,
            ...STATUS_FIELDS.filter((x) => !value.statusFields.includes(x)),
          ]"
          :key="key"
          class="status-preference"
        >
          <label
            ><input type="checkbox" :checked="value.statusFields.includes(key)" @change="toggle(key)" />{{
              labels[key]
            }}</label
          >
          <div v-if="value.statusFields.includes(key)">
            <button class="outline" :aria-label="'上移' + labels[key]" @click="move(key, -1)">↑</button
            ><button class="outline" :aria-label="'下移' + labels[key]" @click="move(key, 1)">↓</button>
          </div>
        </div>
        <p class="muted small">布局和主题仅保存在此设备，不修改 Codex CLI 配置。</p>
        <div class="appearance-actions">
          <button class="outline" @click="value = defaults()">恢复默认</button
          ><button class="primary" @click="emit('save', value)">保存设置</button>
        </div>
      </div>
    </section>
  </div>
</template>
<style scoped>
.appearance-form {
  display: grid;
  gap: 15px;
}
.appearance-form > label {
  display: grid;
  gap: 8px;
}
.appearance-form select {
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel);
  color: var(--text);
}
.status-preference {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
}
.status-preference label {
  display: flex;
  gap: 8px;
  align-items: center;
}
.appearance-actions {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
</style>
