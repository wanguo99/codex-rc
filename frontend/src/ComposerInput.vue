<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
const draft = defineModel<string>({ required: true })
const templates = defineModel<string[]>('templates', { required: true })
const props = defineProps<{ disabled: boolean; placeholder: string }>()
const emit = defineEmits<{ keydown: [KeyboardEvent] }>()
const area = ref<HTMLTextAreaElement | null>(null)
const showTemplates = ref(false)
const note = ref('')
function resize() {
  const el = area.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(160, Math.max(34, el.scrollHeight)) + 'px'
}
watch(draft, () => void nextTick(resize), { flush: 'post' })
onMounted(() => {
  resize()
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => window.removeEventListener('resize', resize))
function save() {
  const text = draft.value.trim()
  if (!text || text.length > 2000 || templates.value.length >= 20) {
    note.value = '常用提示词最多 20 条，每条 1–2000 字。'
    return
  }
  if (!templates.value.includes(text)) templates.value = [...templates.value, text]
  note.value = '已添加，仅保留在本次页面登录期间。'
}
function apply(text: string) {
  if (props.disabled) return
  if (draft.value.trim() && draft.value !== text && !window.confirm('用这条提示词替换当前未发送草稿？'))
    return
  draft.value = text
  showTemplates.value = false
  void nextTick(() => area.value?.focus())
}
</script>
<template>
  <div class="composer-input">
    <div v-if="showTemplates" class="template-panel" aria-label="常用提示词">
      <small class="muted">手动维护，仅当前页面保留，点击填入草稿，不自动发送。</small>
      <div class="template-actions">
        <button class="outline" :disabled="disabled || !draft.trim()" @click="save">收藏当前草稿</button>
        <button v-if="templates.length" class="outline" @click="templates = []">清空常用提示词</button>
      </div>
      <div v-for="(text, i) in templates" :key="text" class="template-row">
        <button class="template-text outline" :disabled="disabled" :title="text" @click="apply(text)">
          {{ text }}
        </button>
        <button
          class="outline"
          aria-label="移除常用提示词"
          @click="templates = templates.filter((_, n) => n !== i)"
        >
          ×
        </button>
      </div>
      <small v-if="note" class="muted" role="status">{{ note }}</small>
    </div>
    <textarea
      ref="area"
      v-model="draft"
      aria-label="会话消息输入"
      rows="1"
      :disabled="disabled"
      :placeholder="placeholder"
      @keydown="emit('keydown', $event)"
    />
    <button
      class="outline template-toggle"
      :aria-expanded="showTemplates"
      :disabled="disabled"
      @click="showTemplates = !showTemplates"
    >
      {{ showTemplates ? '收起常用提示词' : '常用提示词' }}
    </button>
  </div>
</template>
