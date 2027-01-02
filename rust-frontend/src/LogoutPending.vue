<script setup lang="ts">
defineProps<{ phase: 'sending' | 'unknown' | 'active' | 'replaced'; busy: boolean }>()
defineEmits<{ retry: []; check: []; change: [] }>()
</script>
<template>
  <div class="login-shell">
    <section class="login-card">
      <h1>工作台已锁定</h1>
      <p role="status">
        {{
          phase === 'sending'
            ? '正在退出原设备。'
            : phase === 'replaced'
              ? '浏览器已切换登录身份，无法核对原设备。'
              : phase === 'active'
                ? '原设备仍已登录，请重试退出。'
                : '退出结果未确认，请恢复连接后核对。'
        }}
      </p>
      <button v-if="phase === 'replaced'" class="primary" :disabled="busy" @click="$emit('change')">
        继续使用当前身份
      </button>
      <template v-else>
        <button class="primary" :disabled="busy" @click="$emit('retry')">重试退出</button>
        <button class="outline" :disabled="busy" @click="$emit('check')">核对登录状态</button>
      </template>
    </section>
  </div>
</template>
