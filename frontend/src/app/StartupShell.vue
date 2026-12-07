<script setup lang="ts">
defineProps<{ error?: Error }>()
</script>

<template>
  <main class="login-shell" aria-label="Codex RC" data-codex-startup>
    <strong>Codex RC</strong>
    <p role="status">{{ error ? '工作台资源未加载，请重新加载。' : '正在加载工作台…' }}</p>
    <a href="">重新加载</a>
  </main>
</template>
