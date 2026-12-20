<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef } from 'vue'
import { definitelyNotSent } from '../api'
import type { LifecyclePort } from '../adapters/ports'
import type { DirectorySelection, DirectoryTreePage, DirectoryTreeQuery } from '../domain/lifecycle'
import type { EnvironmentScope } from '../domain/scope'

const props = defineProps<{
  scope: EnvironmentScope
  read: LifecyclePort['browseDirectories']
  busy: boolean
  mkdir: LifecyclePort['createDirectory']
}>()
const emit = defineEmits<{ select: [choice: DirectorySelection | null]; creating: [value: boolean] }>()
const page = shallowRef<DirectoryTreePage>()
const showHidden = ref(false)
const visible = computed(() => {
  const items = page.value?.items ?? []
  return showHidden.value ? items : items.filter((item) => !item.name.startsWith('.'))
})
const parent = computed(() => page.value?.breadcrumbs.at(-2))
const entries = useTemplateRef<HTMLElement>('entries')
const breadcrumbs = useTemplateRef<HTMLElement>('breadcrumbs')
const editing = ref(false)
const name = ref('')
const nameInput = useTemplateRef<HTMLInputElement>('nameInput')
const createError = ref('')
const loading = ref(false)
const error = ref('')
const disabled = computed(() => props.busy || loading.value)
const controller = new AbortController()
const seen = new Set<string>()
let last: DirectoryTreeQuery = { directory: null, cursor: null }

async function load(directory: string | null, cursor: string | null = null) {
  if (disabled.value) return
  editing.value = false
  last = { directory, cursor }
  emit('select', null)
  error.value = ''
  loading.value = true
  const keepFocus = document.activeElement?.matches('.directory-browser button:focus-visible')
  try {
    const result = await props.read(props.scope, last, controller.signal)
    if (controller.signal.aborted) return
    if (cursor) {
      const previous = page.value
      if (!previous || previous.cwd !== result.cwd) throw new Error('目录已变化，请重新浏览。')
      if (result.nextCursor && seen.has(result.nextCursor)) throw new Error('目录分页未推进。')
      seen.add(cursor)
      const nodes = new Map([...previous.items, ...result.items].map((item) => [item.name, item]))
      page.value = { ...result, items: [...nodes.values()] }
    } else {
      seen.clear()
      page.value = result
      await nextTick()
      if (entries.value) entries.value.scrollTop = 0
      if (breadcrumbs.value) breadcrumbs.value.scrollLeft = breadcrumbs.value.scrollWidth
    }
    if (!controller.signal.aborted) choose()
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message
  } finally {
    loading.value = false
    if (keepFocus && document.activeElement === document.body) entries.value?.focus({ preventScroll: true })
  }
}
function choose() {
  if (!page.value?.selectionToken) return
  emit('select', { directoryId: page.value.cwd, directoryToken: page.value.selectionToken })
}
async function editName() {
  if (disabled.value || !page.value?.selectionToken) return
  editing.value = true
  name.value = ''
  createError.value = ''
  emit('select', null)
  await nextTick()
  nameInput.value?.focus()
}
function cancel() {
  if (disabled.value) return
  editing.value = false
  createError.value = ''
  choose()
}
async function createFolder() {
  const parent = page.value?.breadcrumbs.at(-1)?.token
  if (!parent || !editing.value || disabled.value || !name.value.trim()) return
  loading.value = true
  let verify = false
  emit('creating', true)
  createError.value = ''
  try {
    const result = await props.mkdir(props.scope, { parent, name: name.value.trim() }, controller.signal)
    if (controller.signal.aborted) return
    editing.value = false
    seen.clear()
    last = { directory: result.breadcrumbs.at(-1)!.token, cursor: null }
    page.value = result
    choose()
    await nextTick()
    if (entries.value) entries.value.scrollTop = 0
    if (breadcrumbs.value) breadcrumbs.value.scrollLeft = breadcrumbs.value.scrollWidth
  } catch (e) {
    if (controller.signal.aborted) return
    verify = !definitelyNotSent(e)
    createError.value = verify ? '创建结果未确认，请核对父目录，勿重复创建。' : (e as Error).message
  } finally {
    loading.value = false
    if (!controller.signal.aborted) emit('creating', false)
  }
  if (verify) {
    editing.value = false
    await nextTick()
    if (!controller.signal.aborted) await load(parent)
  }
}
onMounted(() => load(null))
onBeforeUnmount(() => controller.abort())
</script>

<template>
  <div class="directory-browser">
    <div class="directory-navigation">
      <button class="outline" :disabled="disabled" @click="load(null)">主目录</button>
      <button
        class="outline"
        aria-label="返回上级目录"
        :disabled="disabled || !parent"
        @click="parent && load(parent.token)"
      >
        ↑ 上级
      </button>
      <button
        class="secondary"
        :disabled="disabled || !!error || !page?.selectionToken || editing"
        @click="editName"
      >
        新建目录
      </button>
    </div>
    <label class="hidden-toggle">
      <input v-model="showHidden" type="checkbox" :disabled="busy" />
      显示隐藏目录
    </label>
    <nav v-if="page" ref="breadcrumbs" class="breadcrumbs" aria-label="目录路径">
      <template v-for="(item, index) in page.breadcrumbs" :key="item.token">
        <span v-if="index" aria-hidden="true">›</span>
        <button
          :title="item.name"
          :disabled="disabled"
          :aria-current="index === page.breadcrumbs.length - 1 ? 'page' : undefined"
          @click="load(item.token)"
        >
          {{ item.name }}
        </button>
      </template>
    </nav>
    <output v-if="page" class="directory-path mono" aria-label="当前目录">{{ page.cwd }}</output>
    <form v-if="editing" class="new-folder" @submit.prevent="createFolder" @keydown.esc.stop="cancel">
      <input
        ref="nameInput"
        v-model="name"
        aria-label="目录名称"
        placeholder="输入目录名称"
        maxlength="255"
        autocomplete="off"
        :disabled="disabled"
      />
      <button type="button" class="outline" :disabled="disabled" @click="cancel">取消</button>
      <button class="primary" type="submit" :disabled="disabled || !name.trim()">创建</button>
    </form>
    <p v-if="createError" role="alert" class="error">{{ createError }}</p>
    <p v-if="loading" class="muted small" role="status">
      {{ editing ? '正在创建目录…' : '正在读取服务器目录…' }}
    </p>
    <div v-else-if="error" class="directory-error" role="alert">
      <span class="error">{{ error }}</span>
      <button class="outline" :disabled="disabled" @click="load(last.directory, last.cursor)">重试</button>
    </div>
    <p v-else-if="page && !page.selectionToken" class="muted small">请选择下一级目录。</p>
    <div ref="entries" class="directory-list" :aria-busy="loading" tabindex="-1">
      <template v-if="page">
        <p v-if="!visible.length && !loading && !error" class="muted small">
          {{ page.items.length ? '当前仅有隐藏目录。' : '没有子目录。' }}
        </p>
        <button
          v-for="item in visible"
          :key="item.name"
          class="directory-entry"
          :disabled="disabled"
          @click="load(item.token)"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
            <path d="M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z" />
          </svg>
          <bdi>{{ item.name }}</bdi>
          <span aria-hidden="true">›</span>
        </button>
        <button
          v-if="page.nextCursor && !error"
          class="outline directory-more"
          :disabled="disabled"
          @click="load(last.directory, page.nextCursor)"
        >
          加载更多目录
        </button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.new-folder {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 6px;
}
.new-folder input {
  min-width: 0;
  width: 100%;
}
.new-folder p {
  grid-column: 1/-1;
}
.directory-browser {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 7px;
  font-size: 14px;
}
.hidden-toggle,
.directory-navigation,
.directory-error,
.breadcrumbs,
.directory-entry {
  display: flex;
  align-items: center;
  gap: 7px;
}
.hidden-toggle {
  width: fit-content;
  min-height: 32px;
  cursor: pointer;
}
.directory-navigation {
  flex-wrap: wrap;
}
.directory-navigation .secondary,
.directory-error button {
  margin-left: auto;
  flex: none;
}
.breadcrumbs {
  overflow-x: auto;
  white-space: pre;
  color: var(--muted);
  gap: 2px;
}
.breadcrumbs button {
  flex: none;
  max-width: min(55%, 14rem);
  overflow: hidden;
  text-overflow: ellipsis;
  padding: 6px;
  color: var(--chat-link);
  border-radius: 6px;
}
.breadcrumbs button[aria-current] {
  color: var(--text);
  font-weight: 650;
}
.directory-path {
  max-height: 4.5em;
  overflow: auto;
  color: var(--muted);
  font-size: 12px;
  white-space: pre-wrap;
}
.directory-list {
  height: clamp(130px, 32dvh, 288px);
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: 9px;
  padding: 4px;
}
.directory-list p {
  text-align: center;
  padding: 20px 8px;
}
.directory-entry {
  width: 100%;
  padding: 8px;
  min-height: 42px;
  border-radius: 6px;
  text-align: left;
  white-space: pre-wrap;
}
.directory-entry svg {
  flex: none;
  color: var(--chat-link);
  width: 19px;
}
.directory-entry span {
  margin-left: auto;
  color: var(--muted);
  font-size: 18px;
}
.directory-entry:hover:not(:disabled),
.breadcrumbs button:hover:not(:disabled) {
  background: var(--accent-bg);
}
.directory-more {
  width: 100%;
}
</style>
