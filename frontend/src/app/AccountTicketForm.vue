<script setup lang="ts">
import { ref } from 'vue'
import { request } from '../api'
const emit = defineEmits<{ accepted: [username: string]; cancel: [] }>()
const username = ref(''),
  code = ref(''),
  password = ref(''),
  confirm = ref('')
const purpose = ref<'invite' | 'recovery'>('invite')
const busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  if (password.value !== confirm.value) {
    error.value = '两次新密码输入不一致。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/auth/account-tickets/consume', {
      username: username.value.trim(),
      purpose: purpose.value,
      code: code.value.trim(),
      password: password.value,
    })
    emit('accepted', username.value.trim())
  } catch (e) {
    error.value = e instanceof Error ? e.message : '设置密码失败。'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <form @submit.prevent="submit">
    <label
      >凭据用途<select v-model="purpose">
        <option value="invite">接受邀请</option>
        <option value="recovery">恢复账号</option>
      </select></label
    >
    <label>用户名<input v-model="username" required autocomplete="username" maxlength="40" /></label>
    <label
      >一次性凭据<input v-model="code" type="password" autocomplete="one-time-code" required maxlength="128"
    /></label>
    <label
      >新密码<input
        v-model="password"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
    /></label>
    <label
      >确认新密码<input
        v-model="confirm"
        type="password"
        autocomplete="new-password"
        required
        minlength="12"
        maxlength="256"
    /></label>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <button class="primary" :disabled="busy">设置密码</button>
    <button type="button" class="outline" :disabled="busy" @click="emit('cancel')">返回登录</button>
  </form>
</template>
