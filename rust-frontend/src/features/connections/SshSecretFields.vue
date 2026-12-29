<script setup lang="ts">
import type { useSshInput } from './useSshInput'
import type { SshInput } from '../../ports/enrollment'

const props = defineProps<{
  secret: ReturnType<typeof useSshInput>
  method: SshInput['method']
  canRemember: boolean
}>()
const { password, privateKey, passphrase, rememberPassword, readKey } = props.secret
</script>

<template>
  <label v-if="method === 'password'"
    >SSH 密码<input v-model="password" type="password" required maxlength="1024" autocomplete="off"
  /></label>
  <template v-else>
    <label class="enrollment-wide"
      >OpenSSH Ed25519 私钥<textarea
        v-model="privateKey"
        rows="4"
        required
        maxlength="16384"
        autocomplete="off"
        spellcheck="false"
      />
    </label>
    <label>上传私钥文件<input type="file" @change="readKey" /></label>
    <label
      >私钥解密口令（可选）<input v-model="passphrase" type="password" maxlength="1024" autocomplete="off"
    /></label>
  </template>
  <label v-if="method === 'password' && canRemember" class="remember-ssh enrollment-wide"
    ><input v-model="rememberPassword" type="checkbox" />记住 SSH 密码（加密保存）</label
  >
</template>
