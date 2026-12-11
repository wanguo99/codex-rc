<script setup lang="ts">
import { backdropDismiss } from './backdropDismiss'
import { nextTick, onMounted, ref } from 'vue'
import { ApiError, request } from './api'
import { useDialogFocus } from './dialogFocus'

defineProps<{ username: string; action: string }>()
const emit = defineEmits<{ confirmed: []; cancel: []; expired: [] }>()
const { trap } = useDialogFocus()
const field = ref<HTMLInputElement | null>(null)
const password = ref('')
const error = ref('')
const busy = ref(false)
onMounted(() => void nextTick(() => field.value?.focus({ preventScroll: true })))
function cancel() {
  if (busy.value) return
  password.value = ''
  emit('cancel')
}
async function confirm() {
  if (busy.value || !password.value) return
  const secret = password.value
  password.value = ''
  error.value = ''
  busy.value = true
  try {
    await request('/api/v2/auth/confirm', { password: secret })
    emit('confirmed')
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) emit('expired')
    else error.value = e instanceof Error ? e.message : '身份确认失败，请重试。'
  } finally {
    busy.value = false
    void nextTick(() => field.value?.focus())
  }
}

const backdropEvents = backdropDismiss(cancel)
</script>

<template>
  <Teleport to="body">
    <div class="modal-scrim rc-identity-scrim" v-on="backdropEvents">
      <section
        ref="dialog"
        class="dialog rc-identity-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="rc-identity-title"
        @keydown="trap"
        @keydown.esc.stop="cancel"
      >
        <header class="dialog-header">
          <h2 id="rc-identity-title">确认 Web 账号身份</h2>
          <button class="icon-btn dialog-close" aria-label="关闭身份确认" :disabled="busy" @click="cancel">
            ×
          </button>
        </header>
        <form class="dialog-body identity-confirm-form" @submit.prevent="confirm">
          <p class="muted">
            即将{{ action }}。为保护你的连接，请重新验证 Web 账号 <strong>{{ username }}</strong>。
          </p>
          <p class="identity-hint">
            这里需要的是登录 Codex RC 的密码，不是目标 Linux 的 SSH 密码。验证通过后将继续刚才的操作。
          </p>
          <label
            >Web 账号密码<input
              ref="field"
              v-model="password"
              type="password"
              autocomplete="current-password"
              required
              maxlength="256"
              :disabled="busy"
          /></label>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="identity-actions">
            <button type="button" class="outline" :disabled="busy" @click="cancel">取消</button>
            <button class="primary" :disabled="busy || !password">
              {{ busy ? '正在验证…' : '验证并继续' }}
            </button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.rc-identity-scrim {
  z-index: 2000;
}
.rc-identity-dialog {
  width: min(420px, calc(100vw - 24px));
}
.identity-confirm-form {
  display: grid;
  gap: 12px;
}
.identity-confirm-form p {
  margin: 0;
  line-height: 1.5;
}
.identity-confirm-form label {
  display: grid;
  gap: 5px;
  font-size: 14px;
}
.identity-confirm-form input {
  width: 100%;
  min-width: 0;
  font-size: 16px;
}
.identity-hint {
  background: var(--surface-soft);
  padding: 9px 11px;
  border-radius: 8px;
  font-size: 13px;
}
.identity-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
