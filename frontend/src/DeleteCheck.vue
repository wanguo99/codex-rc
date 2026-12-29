<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { deleteBlockMessage, type DeleteDiagnostics } from './domain/lifecycle'

const props = defineProps<{
  inspect: (signal: AbortSignal) => Promise<DeleteDiagnostics>
  threadId: string
  blocked?: boolean
  busy: boolean
}>()
const emit = defineEmits<{ checking: []; confirm: [ids?: string[]] }>()
const relations = { self: '当前会话', attached: '附属会话', fork: '分支会话', descendant: '派生会话' }
const statuses = { idle: '已加载 · 空闲', active: '运行中', notLoaded: '未加载' }
const data = ref<DeleteDiagnostics>()
const loading = ref(false)
const failure = ref(false)
const selected = ref<string[]>([])
const reviewing = ref(false)
let request: AbortController | undefined
function clear() {
  request?.abort()
  data.value = undefined
  selected.value = []
  reviewing.value = loading.value = failure.value = false
}
watch(() => props.blocked, clear)
onBeforeUnmount(clear)
onMounted(check)
async function check() {
  if (props.busy || props.blocked || loading.value) return
  clear()
  emit('checking')
  request = new AbortController()
  const { signal } = request
  loading.value = true
  try {
    const result = await props.inspect(signal)
    if (!Array.isArray(result.items) || result.items.some((item) => !item?.threadId)) throw new Error()
    if (!signal.aborted) data.value = result
  } catch {
    if (!signal.aborted) failure.value = true
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

const reason = computed(() =>
  deleteBlockMessage({
    reason: data.value?.reason ?? 'unverifiable',
    activeReferenceCount: data.value?.activeReferenceCount ?? null,
  }),
)
const verified = computed(() => data.value?.activeReferenceCount === 0 && data.value.truncated === false)
const eligible = computed(() => {
  const result = data.value
  if (!verified.value || result?.reason !== 'attached_dependency' || !result.items.length) return []
  if (
    !result.items.every(
      (item) =>
        item.relation === 'attached' &&
        item.status === 'notLoaded' &&
        item.persistent === true &&
        item.canInclude === true &&
        typeof item.threadId === 'string' &&
        item.threadId &&
        item.threadId !== props.threadId,
    )
  )
    return []
  const ids = result.items.map((item) => item.threadId)
  return new Set(ids).size === ids.length ? ids : []
})
const complete = computed(
  () => eligible.value.length > 0 && eligible.value.every((id) => selected.value.includes(id)),
)
const ordinary = computed(() => verified.value && data.value?.reason === null)
function confirm() {
  if (props.busy || props.blocked || !(ordinary.value || (reviewing.value && complete.value))) return
  const ids = ordinary.value ? undefined : [...eligible.value]
  clear()
  emit('confirm', ids)
}
</script>

<template>
  <section class="delete-check" aria-label="会话占用检查">
    <header>
      <strong>{{ reviewing ? '核对删除范围' : '会话占用' }}</strong>
      <button type="button" class="outline" :disabled="busy || blocked || loading" @click="check">
        复查占用
      </button>
    </header>
    <p v-if="loading" role="status">正在检查占用…</p>
    <p v-else-if="failure" class="error" role="alert">检查失败，请核对连接和服务版本后复查。</p>
    <template v-else-if="data">
      <p v-if="reviewing" class="error" role="alert">
        将永久删除上方主会话及以下 {{ eligible.length }} 个终端侧聊，无法撤销。
      </p>
      <p v-else-if="eligible.length" role="status">
        主会话仍有关联的终端侧聊。若要一起删除，请逐一勾选全部侧聊，再核对删除范围。
      </p>
      <p v-else-if="ordinary" role="status">未发现占用。删除时将再次核验。</p>
      <p v-else role="status">{{ reason }}</p>
      <ul v-if="data.items.length">
        <li v-for="item in data.items" :key="item.threadId">
          <label>
            <input
              v-if="eligible.length && !reviewing"
              v-model="selected"
              type="checkbox"
              :value="item.threadId"
            />
            <span>
              <strong v-if="item.title">{{ item.title }}</strong>
              <code>{{ item.threadId }}</code>
              <span class="muted small"
                >{{
                  item.relation === 'attached' && item.canInclude ? '终端侧聊' : relations[item.relation]
                }}
                · {{ statuses[item.status] }}</span
              >
            </span>
          </label>
        </li>
      </ul>
      <p v-if="data.truncated" class="muted small">仅显示部分已核验的关联会话，无法一起删除。</p>
      <p v-if="data.items.some((item) => item.status === 'idle')" class="muted small">
        空闲会话仍已加载，请先在原终端退出该会话，再复查占用。
      </p>
      <p v-if="data.items.some((item) => item.status === 'active')" class="muted small">
        请等待任务结束并退出相关会话后复查。
      </p>
      <button
        v-if="eligible.length && !reviewing"
        class="outline"
        type="button"
        :disabled="!complete"
        @click="reviewing = true"
      >
        核对删除范围
      </button>
      <button v-if="reviewing" type="button" class="outline" @click="reviewing = false">返回选择</button>
      <button
        v-if="ordinary || reviewing"
        class="danger-button"
        type="button"
        :disabled="blocked || busy"
        @click="confirm"
      >
        {{ reviewing ? '确认删除主会话及 ' + eligible.length + ' 个侧聊' : '确认删除' }}
      </button>
    </template>
  </section>
</template>
<style scoped>
.delete-check,
ul,
label > span {
  display: grid;
  gap: 6px;
  min-width: 0;
}
header,
label {
  display: flex;
  align-items: center;
  gap: 10px;
}
header {
  justify-content: space-between;
}
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  border-radius: 8px;
  padding: 10px;
  background: var(--surface-soft);
}
input {
  flex: none;
  width: 20px;
  height: 20px;
}
button {
  min-height: 44px;
}
</style>
