<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useSecretCopy } from '../../shared/browser/useSecretCopy'
import type { AccountPort, RecoveryMethod, RecoveryQuestion } from '../../ports/account'
import RecoveryQuestionFields from './RecoveryQuestionFields.vue'
import { recoveryMethods } from './recovery'
import { useAccountForm } from './useAccountForm'

const props = defineProps<{ port: AccountPort; admin: boolean }>()
const emit = defineEmits<{ expired: [] }>()
const current = ref<RecoveryMethod | null>()
const method = ref<RecoveryMethod>('code')
const question = ref<RecoveryQuestion | ''>('')
const answer = ref('')
const { secret: code, copied, copySecret: copyCode } = useSecretCopy()
const status = ref('')
const { busy, error, run } = useAccountForm(
  props.port,
  () => {
    answer.value = ''
  },
  () => emit('expired'),
)
onMounted(() =>
  run(
    props.port.recoverySettings,
    (saved) => {
      current.value = saved.method
      method.value = saved.method ?? 'code'
      question.value = saved.question ?? ''
    },
    20000,
    'read',
  ),
)

function save() {
  if (busy.value) return
  status.value = code.value = ''
  return run(
    (signal) => {
      const choice = method.value
      if (choice === 'code') return props.port.saveRecovery({ method: choice }, signal)
      if (!question.value) throw new Error('请选择辅助问题。')
      return props.port.saveRecovery(
        { method: choice, question: question.value, answer: answer.value },
        signal,
      )
    },
    (saved) => {
      current.value = saved.method
      code.value = saved.code
      status.value = '找回设置已保存，旧的自助找回凭据已失效。'
    },
    20000,
  )
}
</script>
<template>
  <form class="recovery-form" @submit.prevent="save">
    <p>当前方式 {{ current ? recoveryMethods[current] : current === null ? '未设置' : '未核验' }}</p>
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
      <button class="outline" type="button" @click="copyCode">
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
