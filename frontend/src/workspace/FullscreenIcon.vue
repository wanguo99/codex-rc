<script setup lang="ts">
defineProps<{ fullscreen: boolean }>()
</script>
<template>
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    aria-hidden="true"
  >
    <path v-if="fullscreen" d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6" />
    <path v-else d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6" />
  </svg>
</template>
