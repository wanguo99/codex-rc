<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { request } from '../api'
import { copyText } from '../clipboard'
import type { components } from '../generated-api-v2'
import RecoveryQuestionFields from './RecoveryQuestionFields.vue'
import {
  recoveryMethods,
  type AccountSeed,
  type RecoveryMethod,
  type RecoveryQuestion,
} from './accountRecovery'

const props = defineProps<{ seed: AccountSeed }>()
const emit = defineEmits<{ accepted: [username: string]; cancel: []; adminRecovery: [username: string] }>()
const username = ref(props.seed.username ?? '')
const code = ref(props.seed.code ?? '')
const password = ref('')
const confirm = ref('')
const question = ref<RecoveryQuestion | ''>('')
const answer = ref('')
const method = ref<RecoveryMethod>('code')
const busy = ref(false)
const error = ref('')
const newCode = ref('')
const copied = ref(false)
const lifetime = new AbortController()
const usesCode = computed(() =>
  props.seed.flow === 'recover' ? method.value !== 'question' : props.seed.flow !== 'register',
)
onBeforeUnmount(() => lifetime.abort())

async function submit() {
  if (busy.value) return
  if (password.value !== confirm.value) {
    error.value = '两次新密码输入不一致。'
    return
  }
  busy.value = true
  error.value = ''
  const name = username.value.trim()
  const credentials = { username: name, password: password.value }
  const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(15000)])
  try {
    if (props.seed.flow === 'register') {
      const result = await request<components['schemas']['RecoveryConfigured']>(
        '/api/v2/auth/register',
        credentials,
        'POST',
        signal,
      )
      newCode.value = result.code ?? ''
      if (newCode.value) return
    } else if (props.seed.flow === 'recover') {
      await request(
        '/api/v2/auth/recover',
        {
          ...credentials,
          ...(usesCode.value ? { code: code.value.trim() } : {}),
          ...(method.value !== 'code' ? { question: question.value, answer: answer.value } : {}),
        },
        'POST',
        signal,
      )
    } else {
      await request(
        '/api/v2/auth/account-tickets/consume',
        {
          ...credentials,
          purpose: props.seed.flow === 'invite' ? 'invite' : 'recovery',
          code: code.value.trim(),
        },
        'POST',
        signal,
      )
    }
    emit('accepted', name)
  } catch (e) {
    if (!lifetime.signal.aborted)
      error.value =
        signal.reason?.name === 'TimeoutError' || (e instanceof Error && e.name === 'TimeoutError')
          ? '请求超时，结果待核对'
          : e instanceof Error
            ? e.message
            : '设置密码失败。'
  } finally {
    busy.value = false
    password.value = confirm.value = answer.value = ''
  }
}
</script>
<template>
  <form v-if="!newCode" @submit.prevent="submit">
    <label>
      用户名<input
        v-model="username"
        required
        autocomplete="username"
        minlength="3"
        maxlength="40"
        :readonly="seed.flow === 'invite' && !!seed.username"
        :placeholder="seed.flow === 'invite' && !seed.username ? '请设置自己的用户名' : undefined"
      />
    </label>
    <label v-if="seed.flow === 'recover'">
      <span id="recovery-form-method">恢复方式</span>
      <select v-model="method" aria-labelledby="recovery-form-method">
        <option v-for="(label, value) in recoveryMethods" :key="value" :value="value">{{ label }}</option>
      </select>
    </label>
    <label v-if="usesCode">
      {{
        seed.flow === 'recover' ? '恢复码' : seed.flow === 'admin-recovery' ? '管理员恢复码' : '一次性凭据'
      }}
      <input v-model="code" type="password" autocomplete="one-time-code" required maxlength="128" />
    </label>
    <RecoveryQuestionFields
      v-if="seed.flow === 'recover' && method !== 'code'"
      v-model:question="question"
      v-model:answer="answer"
    />
    <label>
      新密码
      <input
        v-model="password"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
      />
    </label>
    <label>
      确认新密码
      <input
        v-model="confirm"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
      />
    </label>
    <p v-if="seed.flow === 'recover'" class="muted small">请选择你在用户资料中设置的找回方式。</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <button class="primary" :disabled="busy">{{ seed.flow === 'register' ? '创建账号' : '设置密码' }}</button>
    <button
      v-if="seed.flow === 'recover'"
      type="button"
      class="outline"
      :disabled="busy"
      @click="emit('adminRecovery', username.trim())"
    >
      使用管理员恢复码
    </button>
    <button type="button" class="outline" :disabled="busy" @click="emit('cancel')">返回登录</button>
  </form>
  <div v-else class="login-recovery-result">
    <p role="status">账号已创建。请保存这组单次恢复码，它只显示这一次。</p>
    <label
      >恢复码<input :value="newCode" readonly @focus="($event.target as HTMLInputElement).select()"
    /></label>
    <button
      type="button"
      class="outline"
      @click="
        async () => {
          copied = await copyText(newCode)
        }
      "
    >
      {{ copied ? '已复制' : '复制恢复码' }}
    </button>
    <button type="button" class="primary" @click="emit('accepted', username.trim())">返回登录</button>
  </div>
</template>
<style scoped>
.login-recovery-result {
  display: grid;
  gap: 12px;
}
</style>
