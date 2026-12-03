<script setup lang="ts">
const remember = defineModel<boolean>({ required: true })
</script>

<template>
  <fieldset class="login-duration">
    <legend>登录有效期</legend>
    <label><input v-model="remember" type="radio" name="duration" :value="true" />记住登录 30 天</label>
    <label><input v-model="remember" type="radio" name="duration" :value="false" />仅本次浏览器会话</label>
  </fieldset>
</template>
