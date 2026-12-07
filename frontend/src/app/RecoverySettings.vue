<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { request } from '../api'
import { copyText } from '../clipboard'
import type { components } from '../generated-central-api'
import RecoveryQuestionFields from './RecoveryQuestionFields.vue'
import { recoveryMethods, type RecoveryMethod, type RecoveryQuestion } from './accountRecovery'

const props = defineProps<{ admin: boolean }>()
const endpoint = '/api/v2/auth/recovery-settings'
const current = ref<RecoveryMethod | null>(null)
const method = ref<RecoveryMethod>('code')
const question = ref<RecoveryQuestion | ''>('')
const answer = ref('')
const code = ref('')
const copied = ref(false)
const error = ref('')
const status = ref('')
const busy = ref(true)
const lifetime = new AbortController()
const signal = () => AbortSignal.any([lifetime.signal, AbortSignal.timeout(20000)])
onBeforeUnmount(() => lifetime.abort())
onMounted(async () => {
  try {
    const saved = await request<components['schemas']['RecoverySettings']>(
      endpoint,
      undefined,
      'GET',
      signal(),
    )
    current.value = saved.method ?? null
    method.value = current.value ?? 'code'
    question.value = saved.question ?? ''
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
})
async function save() {
  if (busy.value) return
  busy.value = true
  error.value = status.value = code.value = ''
  copied.value = false
  try {
    const result = await request<components['schemas']['RecoveryConfigured']>(
      endpoint,
      {
        method: method.value,
        ...(method.value !== 'code' ? { question: question.value, answer: answer.value } : {}),
      },
      'POST',
      signal(),
    )
    if (lifetime.signal.aborted) return
    current.value = result.method ?? null
    code.value = result.code ?? ''
    status.value = '找回设置已保存，旧的自助找回凭据已失效。'
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    answer.value = ''
    busy.value = false
  }
}
</script>
<template>
  <form class="recovery-form" @submit.prevent="save">
    <p>当前方式 {{ current ? recoveryMethods[current] : '未设置' }}</p>
    <label>
      <span id="recovery-settings-method">找回方式</span>
      <select v-model="method" aria-labelledby="recovery-settings-method" :disabled="busy">
        <template v-for="(label, value) in recoveryMethods" :key="value">
          <option v-if="!props.admin || value !== 'question'" :value="value">{{ label }}</option>
        </template>
      </select>
    </label>
    <template v-if="method !== 'code'">
      <RecoveryQuestionFields v-model:question="question" v-model:answer="answer" />
      <p class="muted small">编写至少 20 个字符的私密短语。请避开生日、姓名等容易猜到的信息。</p>
    </template>
    <p v-if="method === 'both'" class="muted small">找回时需要同时输入恢复码和辅助问题答案。</p>
    <button class="primary" :disabled="busy">保存找回设置</button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="status" role="status">{{ status }}</p>
    <template v-if="code">
      <label
        >恢复码<input :value="code" readonly @focus="($event.target as HTMLInputElement).select()"
      /></label>
      <p class="muted small">请现在保存恢复码。它只显示一次，成功找回后即失效。</p>
      <button
        class="outline"
        type="button"
        @click="
          async () => {
            copied = await copyText(code)
          }
        "
      >
        {{ copied ? '已复制' : '复制恢复码' }}
      </button>
    </template>
  </form>
</template>
<style scoped>
.recovery-form {
  display: grid;
  gap: 12px;
}
.recovery-form label {
  display: grid;
  gap: 6px;
}
</style>
