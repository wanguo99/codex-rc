<script setup lang="ts">
import { ref } from 'vue'
import { ApiError, request } from './api'
import RememberLogin from './RememberLogin.vue'

const props = defineProps<{ endpoint: string; initial: boolean; rememberDays?: number }>()
const emit = defineEmits<{ changed: []; cancel: []; logout: []; expired: [] }>()
const current = ref(''),
  replacement = ref(''),
  confirmation = ref(''),
  remember = ref(true)
const busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  if (replacement.value !== confirmation.value) {
    error.value = '两次新密码输入不一致。'
    return
  }
  if (replacement.value.length < 12) {
    error.value = '新密码至少需要 12 个字符。'
    return
  }
  busy.value = true
  error.value = ''
  const body = {
    currentPassword: current.value,
    newPassword: replacement.value,
    remember: props.rememberDays !== 0 && remember.value,
  }
  try {
    await request(props.endpoint, body)
    current.value = replacement.value = confirmation.value = ''
    emit('changed')
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) emit('expired')
    error.value = e instanceof Error ? e.message : '密码修改失败。'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <form @submit.prevent="submit" class="password-change-form">
    <p v-if="initial" class="muted">首次登录请修改初始密码。设置完成后即可进入工作台。</p>
    <label
      >当前密码<input
        v-model="current"
        type="password"
        autocomplete="current-password"
        required
        maxlength="512"
    /></label>
    <label
      >新密码<input
        v-model="replacement"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
        placeholder="至少 12 个字符"
    /></label>
    <label
      >确认新密码<input
        v-model="confirmation"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
    /></label>
    <RememberLogin v-model="remember" :days="rememberDays" />
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button class="primary" :disabled="busy || !current || !replacement || !confirmation">
      {{ busy ? '正在修改…' : '修改密码' }}
    </button>
    <button v-if="initial" type="button" class="outline" :disabled="busy" @click="emit('logout')">
      退出登录
    </button>
    <button v-else type="button" class="outline" :disabled="busy" @click="emit('cancel')">取消</button>
  </form>
</template>
<style scoped>
.password-change-form {
  display: grid;
  gap: 10px;
  width: 100%;
  min-width: 0;
}
.password-change-form label {
  display: grid;
  gap: 5px;
}
.password-change-form input {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  font-size: 1rem;
}
</style>
