<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError, IdentityConfirmationCancelled, opaqueId, request } from './api'
import type { components } from './generated-central-api'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const props = defineProps<{ target: Schema<'TargetView'> }>()
const emit = defineEmits<{ changed: []; fail: [error: unknown] }>()
const root = '/api/v2/targets/' + encodeURIComponent(props.target.id)
const busy = ref(false)
const error = ref('')
const reviewOpen = ref(false)
const operations = ref<Schema<'LegacyOperation'>[]>([])
let active = true
let timer: ReturnType<typeof setTimeout>

function report(cause: unknown) {
  if (!active || cause instanceof IdentityConfirmationCancelled) return
  if (cause instanceof ApiError && (cause.status === 401 || cause.status === 404)) emit('fail', cause)
  else error.value = cause instanceof Error ? cause.message : '本机操作未完成。'
}
async function poll() {
  try {
    const status = await request<Schema<'TargetView'>>(root)
    if (active && status.connectionState !== props.target.connectionState) emit('changed')
  } catch (cause) {
    report(cause)
  } finally {
    if (active) timer = setTimeout(poll, props.target.connectionState === 'connecting' ? 750 : 5000)
  }
}
async function perform(work: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await work()
    if (active) emit('changed')
  } catch (cause) {
    report(cause)
  } finally {
    busy.value = false
  }
}
function connect() {
  void perform(() => request('/api/v2/local-target/connect', { operationId: opaqueId() }))
}
function disconnect() {
  void perform(() => request('/api/v2/local-target/disconnect', {}))
}
function remove() {
  if (window.confirm('从工作台移除本机环境及其工作台偏好？'))
    void perform(() => request(root, undefined, 'DELETE'))
}
function rename() {
  const label = window.prompt('本机环境名称', props.target.label)?.trim()
  if (label && label !== props.target.label)
    void perform(() => request(root, { label, expectedRevision: props.target.configRevision }, 'PATCH'))
}
async function readOperations() {
  const result = await request<Schema<'LocalLegacyOperations'>>('/api/v2/local-target/legacy-operations')
  if (active) operations.value = result.items
}
async function toggleReview() {
  reviewOpen.value = !reviewOpen.value
  if (reviewOpen.value) {
    try {
      await readOperations()
    } catch (cause) {
      report(cause)
    }
  }
}
function review(id: string) {
  if (!window.confirm('确认已在原终端核对这条旧 Local 操作的结果？')) return
  void perform(async () => {
    await request('/api/v2/local-target/legacy-operations/' + encodeURIComponent(id) + '/review', {
      confirmed: true,
    })
    await readOperations()
  })
}
onMounted(poll)
onBeforeUnmount(() => {
  active = false
  clearTimeout(timer)
})
</script>
<template>
  <div>
    <button
      v-if="target.connectionState === 'online' || target.connectionState === 'connecting'"
      class="outline"
      :disabled="busy"
      @click="disconnect"
    >
      断开本机
    </button>
    <button v-else class="outline" :disabled="busy" @click="connect">连接本机</button>
    <button class="outline" :disabled="busy" @click="rename">重命名</button>
    <button class="outline" :disabled="busy" @click="remove">移除</button>
    <button class="outline" :aria-expanded="reviewOpen" @click="toggleReview">核对旧 Local 操作</button>
    <p v-if="target.connectionState === 'failed'" class="error" role="alert">
      本机连接失败，请检查服务账号下的 Codex Daemon 和 Socket。
    </p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div v-if="reviewOpen">
      <p v-if="!operations.length">没有待核对的旧 Local 操作。</p>
      <div v-for="item in operations" :key="item.operationId">
        <code>{{ item.operationId }}</code>
        <button class="outline" :disabled="busy" @click="review(item.operationId)">已在原终端核对</button>
      </div>
    </div>
  </div>
</template>
