<script setup lang="ts">
withDefaults(defineProps<{ days?: number }>(), { days: 30 })
const remember = defineModel<boolean>({ required: true })
</script>

<template>
  <fieldset class="login-duration">
    <legend>登录有效期</legend>
    <label v-if="days"
      ><input v-model="remember" type="radio" name="duration" :value="true" />记住登录 {{ days }} 天</label
    >
    <label v-if="days"
      ><input v-model="remember" type="radio" name="duration" :value="false" />仅本次浏览器会话</label
    ><span v-else>仅本次浏览器会话</span>
  </fieldset>
</template>
