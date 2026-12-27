<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue'
import { definitelyNotSent } from '../api'
import { changePlanTool, checkPlanTool, readPlanTool, type PlanTool } from '../adapters/planTool'
import { operationSettled } from '../domain/operation'
import type { EnvironmentScope } from '../domain/scope'
import type { ThreadSummary } from '../domain/session'

// Both entry points key this panel to a single connection epoch.
const PlanRelease = defineAsyncComponent(() => import('./PlanRelease.vue'))
const props = defineProps<{
  scope: EnvironmentScope
  thread?: ThreadSummary
  receivedSteps?: boolean
  label: string
  disabled: boolean
}>()
const releasing = defineModel<boolean>('releasing')
const lifetime = new AbortController()
const snapshot = ref<PlanTool>()
const busy = ref('')
const notice = ref('')
const confirming = ref(false)
const receipt = ref('')
defineExpose({ pending: computed(() => !!(busy.value || receipt.value)) })
const checked = ref(false)
const opened = ref(false)
const action = computed(() => (snapshot.value?.effective ? '关闭' : '开启'))
const rejected = '设置未保存，请核对配置和操作记录。'
const unavailable = {
  unsupported: '当前 Codex 版本或连接不支持此设置。',
  unverified: '无法核对账号配置，暂不可改。',
  profile: '独立配置生效中，账号默认值只读。',
  overridden: '此项已被其他配置覆盖。',
}
onBeforeUnmount(() => lifetime.abort())
watch(
  () => props.disabled,
  () => {
    confirming.value = false
  },
)

function toggle(event: Event) {
  opened.value = (event.currentTarget as HTMLDetailsElement).open
  confirming.value = false
  checked.value = false
  if (opened.value && !busy.value && !receipt.value && !releasing.value) void load()
}
async function load(message = '') {
  busy.value = '正在核对配置…'
  notice.value = message
  snapshot.value = undefined
  try {
    snapshot.value = await readPlanTool(props.scope, lifetime.signal)
    receipt.value = snapshot.value.pendingOperationId ?? ''
  } catch {
    notice.value += '无法读取配置，请核对连接和权限。'
  } finally {
    busy.value = ''
  }
}

async function submit(review = false) {
  const { signal } = lifetime
  const { scope } = props
  const id = receipt.value
  if (busy.value || !opened.value || signal.aborted || releasing.value) return
  const settings = snapshot.value
  const revision = settings?.writable ? (settings.revision ?? '') : ''
  if (!id && (props.disabled || !confirming.value || !revision)) return
  if (
    review &&
    (!id || !checked.value || props.disabled || !window.confirm('确认已核对配置？不会重新写入。'))
  )
    return
  const enable = !settings?.effective
  checked.value = false
  confirming.value = false
  busy.value = id ? '正在核对结果…' : '正在保存…'
  notice.value = ''
  try {
    // Once dispatched, retain only the original operation ID for checks.
    // A timeout or a response from another target must never trigger a second write.
    const result = id
      ? await checkPlanTool(scope, id, signal, review)
      : await changePlanTool(scope, enable, revision, (key) => {
          receipt.value = key
        })
    if (signal.aborted) return
    if (!operationSettled(result)) {
      if (id && result.state === 'unknown') {
        await load()
        checked.value = id === receipt.value && snapshot.value?.effective != null
      }
      return
    }
    receipt.value = ''
    if (result.state === 'rejected') await load(rejected)
    else {
      await load()
      if (snapshot.value && result.state === 'confirmed' && !id)
        notice.value =
          snapshot.value.enabled === enable
            ? '账号配置已保存。已加载的会话仍沿用原设置。'
            : '配置已变化，请重新核对。'
    }
  } catch (error) {
    if (signal.aborted) return
    if (!receipt.value || (!id && definitelyNotSent(error))) {
      receipt.value = ''
      await load(rejected)
    }
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <details class="plan-tool" @toggle="toggle">
    <summary>计划工具设置</summary>
    <div class="tool-content">
      <strong dir="auto">{{ label }} · 系统账号</strong>
      <p v-if="busy" role="status">{{ busy }}</p>
      <template v-else-if="receipt">
        <p role="status">保存结果待核对，请勿重复提交。</p>
        <code>{{ receipt }}</code>
        <template v-if="checked && snapshot">
          <p>
            当前账号配置{{
              snapshot.enabled === null ? '未单独设置' : snapshot.enabled ? '已开启' : '已关闭'
            }}。核对后可再次修改。
          </p>
          <button type="button" class="outline" :disabled="disabled" @click="submit(true)">已核对配置</button>
        </template>
        <button type="button" class="outline" @click="submit()">核对结果</button>
      </template>
      <template v-else>
        <p v-if="notice" role="status">{{ notice }}</p>
        <button v-if="!snapshot" type="button" class="outline" @click="load()">重试读取设置</button>
        <template v-else>
          <p v-if="snapshot.reason">{{ unavailable[snapshot.reason] }}</p>
          <p v-else-if="!snapshot.writable">当前账号仅可查看设置。</p>
          <template v-else>
            <p>
              账号配置 · <code>update_plan</code> {{ snapshot.effective ? '已开启' : '已关闭'
              }}{{ snapshot.enabled === null ? '（继承）' : '' }}
            </p>
            <p v-if="thread">
              {{
                receivedSteps
                  ? '当前会话已收到原生阶段清单。'
                  : '当前会话尚未收到阶段清单，无法确认工具是否生效。'
              }}
            </p>
            <p class="muted">仅新建或卸载后恢复的会话读取新设置。请在普通模式下生成或更新计划。</p>
            <template v-if="confirming">
              <p>确认修改目标机的 <code>config.toml</code>？同账号的其他客户端也会受影响。</p>
              <div class="tool-actions">
                <button type="button" class="outline" @click="confirming = false">取消</button>
                <button type="button" class="primary" :disabled="disabled" @click="submit()">
                  确认{{ action }}
                </button>
              </div>
            </template>
            <button
              v-else
              type="button"
              class="outline"
              :disabled="disabled || releasing"
              @click="confirming = true"
            >
              {{ action }}计划工具
            </button>
            <PlanRelease
              v-if="thread && snapshot.enabled != null && !confirming"
              :scope="scope"
              :thread="thread"
              :enabled="snapshot.enabled"
              :disabled="disabled || !opened"
              @lock="releasing = $event"
            />
          </template>
        </template>
      </template>
    </div>
  </details>
</template>

<style scoped>
.plan-tool {
  overflow-wrap: anywhere;
  font-size: 14px;
}
summary {
  line-height: 44px;
  cursor: pointer;
  font-weight: 600;
}
.tool-content,
:deep(.tool-actions) {
  display: grid;
  gap: 8px;
}
:deep(.tool-actions) {
  grid-template-columns: 1fr 1fr;
}
:deep(button) {
  min-height: 44px;
}
</style>
