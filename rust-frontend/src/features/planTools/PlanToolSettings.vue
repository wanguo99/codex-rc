<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { definitelyNotSent } from '../../shared/requestFailure'
import type { PlanTool, PlanSettingsPort } from '../../ports/planTools'
import { usePlanTools } from './usePlanTools'
import { operationSettled } from '../../domain/operation'
import type { EnvironmentScope } from '../../domain/scope'
import type { ThreadSummary } from '../../domain/session'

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
const { service, lifetime, current } = usePlanTools(props)
const { signal } = lifetime
const valid = () => current.value && !signal.aborted
let api: PlanSettingsPort
const snapshot = ref<PlanTool>()
const busy = ref('')
const notice = ref('')
const confirming = ref(false)
const receipt = ref('')
defineExpose({ pending: computed(() => !!(busy.value || receipt.value)) })
const checked = ref(false)
const opened = ref(false)
const available = () => valid() && opened.value && !releasing.value
const action = computed(() => (snapshot.value?.effective ? '关闭' : '开启'))
const rejected = '设置未保存，请核对配置和操作记录。'
const unavailable = {
  unsupported: '当前 Codex 版本或连接不支持此设置。',
  unverified: '无法核对账号配置，暂不可改。',
  profile: '独立配置生效中，账号默认值只读。',
  overridden: '此项已被其他配置覆盖。',
}
// Retire any confirmation in progress. A temporary lock may still show
// the already read configuration, with the manual action disabled.
let revisionOfReview = 0
watch(
  [current, () => props.disabled, releasing, opened],
  ([same, , applying, visible]) => {
    revisionOfReview++
    confirming.value = false
    if (!same || applying || !visible) checked.value = false
  },
  { flush: 'sync' },
)

function toggle(event: Event) {
  opened.value = (event.currentTarget as HTMLDetailsElement).open
  if (!receipt.value) void load()
}
async function load(message = '', retry = false) {
  if (!service || !valid() || (!retry && (!opened.value || busy.value || releasing.value))) return
  busy.value = '正在核对配置…'
  notice.value = message
  snapshot.value = undefined
  try {
    api ??= await service.settings()
    if (!valid()) return
    const result = await api.read(props.scope, signal)
    if (!valid()) return
    snapshot.value = result
    receipt.value = result.pendingOperationId ?? ''
  } catch {
    notice.value += '无法读取配置，请核对连接和权限。'
  } finally {
    busy.value = ''
  }
}

async function submit(review = false) {
  const { scope } = props
  const id = receipt.value
  if (!available() || busy.value) return
  const settings = snapshot.value
  const revision = settings?.writable ? (settings.revision ?? '') : ''
  if (!id && (props.disabled || !confirming.value || !revision)) return
  if (
    review &&
    (!id || !checked.value || props.disabled || !window.confirm('确认已核对配置？不会重新写入。'))
  )
    return
  const reviewedAt = revisionOfReview
  const ready = () =>
    available() && !props.disabled && receipt.value === id && reviewedAt === revisionOfReview
  const enable = !settings?.effective
  checked.value = false
  confirming.value = false
  busy.value = id ? '正在核对结果…' : '正在保存…'
  notice.value = ''
  try {
    // Once dispatched, retain only the original operation ID for checks.
    // A timeout or a response from another target must never trigger a second write.
    const result = id
      ? await api.check(scope, id, signal, review, ready)
      : await api.change(scope, enable, revision, (key) => {
          receipt.value = key
        })
    if (!valid()) return
    if (!operationSettled(result)) {
      if (id && result.state === 'unknown') {
        await load('', true)
        checked.value = ready() && snapshot.value?.effective != null
      }
      return
    }
    receipt.value = ''
    if (result.state === 'rejected') await load(rejected, true)
    else {
      await load('', true)
      if (snapshot.value && result.state === 'confirmed' && !id)
        notice.value =
          snapshot.value.enabled === enable
            ? '账号配置已保存。已加载的会话仍沿用原设置。'
            : '配置已变化，请重新核对。'
    }
  } catch (error) {
    if (!valid()) return
    if (!receipt.value || (!id && definitelyNotSent(error))) {
      receipt.value = ''
      await load(rejected, true)
    }
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <details v-if="service" class="plan-tool" @toggle="toggle">
    <!-- Native toggle events can coalesce across a quick close and reopen. -->
    <summary @click="opened = false">计划工具设置</summary>
    <div class="tool-content">
      <template v-if="current">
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
            <button type="button" class="outline" :disabled="disabled" @click="submit(true)">
              已核对配置
            </button>
          </template>
          <button type="button" class="outline" @click="submit()">核对结果</button>
        </template>
        <template v-else-if="opened">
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
            </template>
          </template>
        </template>
      </template>
      <PlanRelease
        v-if="thread && snapshot?.writable && snapshot.enabled != null && !confirming && !receipt"
        :scope="scope"
        :thread="thread"
        :enabled="snapshot.enabled"
        :disabled="disabled || !opened || !current"
        @lock="releasing = $event"
      />
    </div>
  </details>
</template>

<style>
.plan-tool {
  overflow-wrap: anywhere;
  font-size: 14px;
}
.plan-tool summary {
  line-height: 44px;
  cursor: pointer;
  font-weight: 600;
}
.plan-tool .tool-content,
.plan-tool .tool-actions {
  display: grid;
  gap: 8px;
}
.plan-tool .tool-actions {
  grid-template-columns: 1fr 1fr;
}
.plan-tool button {
  min-height: 44px;
}
</style>
