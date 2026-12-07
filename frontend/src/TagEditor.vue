<script setup lang="ts">
import { computed, ref } from 'vue'
import { useDialogFocus } from './dialogFocus'
import TagDots from './TagDots.vue'
import { makeTag, TAG_COLORS, isSystemMarkId, type SessionTag, type TagColor } from './sessionTags'

const props = defineProps<{
  tags: SessionTag[]
  selected?: string[]
  title: string
  busy?: boolean
  error?: string
  notice?: string
}>()
const emit = defineEmits<{ close: []; save: [tags: SessionTag[], selected: string[]] }>()
const { dialog, trap } = useDialogFocus()
const tags = ref(props.tags.map((tag) => ({ ...tag })))
const chosen = ref([...(props.selected ?? [])])
const editableTags = computed(() => tags.value.filter((tag) => !isSystemMarkId(tag.id)))
const selecting = computed(() => props.selected !== undefined)
const editing = ref('')
const name = ref('')
const color = ref<TagColor>('blue')
const symbol = ref('')
const validation = ref('')
function clearForm() {
  editing.value = ''
  name.value = ''
  color.value = 'blue'
  symbol.value = ''
  validation.value = ''
}
function edit(tag: SessionTag) {
  editing.value = tag.id
  name.value = tag.label
  color.value = tag.color
  symbol.value = tag.symbol
  validation.value = ''
}
function remove(tag: SessionTag) {
  tags.value = tags.value.filter((item) => item.id !== tag.id)
  chosen.value = chosen.value.filter((id) => id !== tag.id)
  if (editing.value === tag.id) clearForm()
}
function applyForm() {
  try {
    if (!editing.value && tags.value.length >= 64) throw new Error('最多 64 个标签。')
    const tag = makeTag(name.value, color.value, symbol.value, editing.value || undefined)
    if (
      editableTags.value.some(
        (t) => t.id !== tag.id && t.label.toLocaleLowerCase() === tag.label.toLocaleLowerCase(),
      )
    )
      throw new Error('标签名称已存在。')
    if (editing.value) tags.value = tags.value.map((t) => (t.id === tag.id ? tag : t))
    else {
      tags.value.push(tag)
      if (selecting.value && chosen.value.length < 16) chosen.value.push(tag.id)
    }
    clearForm()
    return true
  } catch (e) {
    validation.value = (e as Error).message
    return false
  }
}
function save() {
  if (props.busy) return
  if ((name.value.trim() || editing.value) && !applyForm()) return
  emit('save', tags.value, chosen.value)
}
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      ref="dialog"
      class="dialog tag-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="管理会话标签"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div>
          <h2>{{ selecting ? '编辑会话标签' : '标签管理' }}</h2>
          <p class="muted small">{{ title }}</p>
        </div>
        <button
          class="icon-btn dialog-close"
          aria-label="关闭标签管理"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body tag-editor-body">
        <p class="muted small">
          {{ selecting ? '选择一个或多个标签（每个会话最多 16 个）。' : '创建或整理可用于本环境的标签。' }}
          删除标签不会删除会话。
        </p>
        <div class="tag-editor-list">
          <div v-for="tag in editableTags" :key="tag.id" class="tag-editor-row">
            <label v-if="selecting" class="tag-choice">
              <input
                type="checkbox"
                v-model="chosen"
                :value="tag.id"
                :aria-label="'选择标签 ' + tag.label"
                :disabled="busy || (chosen.length >= 16 && !chosen.includes(tag.id))"
              />
              <TagDots :tags="[tag]" full />
            </label>
            <TagDots v-else :tags="[tag]" full class="tag-choice" />
            <button class="outline" :aria-label="'编辑标签 ' + tag.label" :disabled="busy" @click="edit(tag)">
              编辑
            </button>
            <button
              class="outline"
              :aria-label="'移除标签 ' + tag.label"
              :disabled="busy"
              @click="remove(tag)"
            >
              移除
            </button>
          </div>
          <p v-if="!editableTags.length" class="muted small">暂无标签，可在下方新建。</p>
        </div>
        <form class="tag-editor-form" @submit.prevent="applyForm">
          <strong>{{ editing ? '编辑标签' : '新建标签' }}</strong>
          <label
            >名称
            <input
              v-model="name"
              maxlength="32"
              placeholder="例如：项目 A"
              :disabled="busy"
              aria-label="标签名称"
          /></label>
          <div class="tag-form-grid">
            <label
              >颜色
              <select v-model="color" aria-label="标签颜色" :disabled="busy">
                <option v-for="item in TAG_COLORS" :key="item.id" :value="item.id">{{ item.label }}</option>
              </select>
            </label>
            <label
              >符号（可选）
              <input v-model="symbol" maxlength="16" aria-label="标签符号" placeholder="★" :disabled="busy" />
            </label>
          </div>
          <p v-if="validation" role="alert" class="error small">{{ validation }}</p>
          <div class="tag-form-actions">
            <button v-if="editing" type="button" class="outline" @click="clearForm">取消编辑</button>
            <button type="submit" class="outline" :disabled="busy || !name.trim()">
              {{ editing ? '更新标签' : '添加标签' }}
            </button>
          </div>
        </form>
        <p v-if="notice" class="muted small">{{ notice }}</p>
        <p v-if="error" role="alert" class="error">{{ error }}</p>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="busy" @click="emit('close')">取消</button>
        <button class="primary" :disabled="busy" @click="save">{{ busy ? '正在保存…' : '保存' }}</button>
      </footer>
    </section>
  </div>
</template>
<style scoped>
.tag-dialog {
  max-width: 460px;
}
.tag-editor-body,
.tag-editor-form {
  display: grid;
  gap: 9px;
}
.tag-editor-list {
  max-height: 30vh;
  overflow: auto;
}
.tag-editor-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 0;
  border-bottom: 1px solid var(--border);
}
.tag-choice {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
  gap: 6px;
}
.tag-editor-row button {
  flex: none;
  font-size: 12px;
  padding: 4px 7px;
}
.tag-editor-form {
  padding: 9px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.tag-editor-form label {
  display: grid;
  gap: 4px;
  min-width: 0;
  color: var(--muted);
  font-size: 12px;
}
.tag-editor-form input,
.tag-editor-form select {
  min-width: 0;
  width: 100%;
  border: 1px solid var(--field-border);
  border-radius: 7px;
  padding: 7px;
  background: var(--field-bg);
  color: var(--field-text);
  font-size: 16px;
}
.tag-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.tag-form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}
</style>
