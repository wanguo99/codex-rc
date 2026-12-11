<script setup lang="ts">
import { backdropDismiss } from './backdropDismiss'
import { computed, onMounted, ref } from 'vue'
import { ACTIONS, type QuickActionId } from './quickActions'
const props = defineProps<{ allowed: QuickActionId[]; title: string }>()
const emit = defineEmits<{ close: []; invoke: [QuickActionId, MouseEvent] }>()
const query = ref(''),
  input = ref<HTMLInputElement | null>(null)
const actions = computed(() =>
  ACTIONS.filter(
    (action) =>
      props.allowed.includes(action.id) &&
      (action.title + action.hint).toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
)
onMounted(() => input.value?.focus())

const backdropEvents = backdropDismiss(() => emit('close'))
</script>
<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="会话快捷动作"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <header class="dialog-header">
        <div>
          <h2>会话快捷动作</h2>
          <p class="muted small">{{ title }}</p>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭快捷动作" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body">
        <input ref="input" v-model="query" placeholder="筛选内置动作" aria-label="筛选快捷动作" />
        <div class="shortcut-list">
          <button
            v-for="action in actions"
            :key="action.id"
            class="outline shortcut-action"
            @click="emit('invoke', action.id, $event)"
          >
            <strong>{{ action.title }}</strong><small class="muted">{{ action.hint }}</small>
          </button>
          <p v-if="!actions.length" class="muted">无匹配的可用内置动作。</p>
        </div>
        <p class="muted small">
          Tab 选择、Enter 执行所选按钮、Esc
          关闭。发送消息时，空闲会话开启新轮，运行中的会话继续当前轮；审批必须人工确认。此处不执行 Shell
          或任意 Codex 命令。
        </p>
      </div>
    </section>
  </div>
</template>
<style scoped>
.shortcut-list {
  display: grid;
  gap: 6px;
  max-height: 48vh;
  overflow: auto;
  margin: 10px 0;
}
.shortcut-action {
  text-align: left;
  display: grid;
  gap: 3px;
  padding: 8px;
  white-space: normal;
}
</style>
