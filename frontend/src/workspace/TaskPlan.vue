<script setup lang="ts">
import { computed, ref } from 'vue'
import { copyText } from '../clipboard'
import type { SessionDetails } from '../domain/session'

const props = defineProps<{ plan: SessionDetails['plan'] }>()
const steps = computed(() => props.plan?.steps ?? [])
const done = computed(() => steps.value.filter((step) => step.status === 'completed').length)
const current = computed(() => steps.value.find((step) => step.status === 'inProgress'))
const statuses: Record<string, string> = { completed: '已完成', inProgress: '进行中', pending: '待开始' }
const example = '请先用计划工具把这个任务拆成可检查的步骤，说明每一步的验收条件，等我确认后再实施。'
const notice = ref('')
async function copyExample() {
  notice.value = (await copyText(example))
    ? '已复制。回到对话后可粘贴、修改并发送。'
    : '复制失败，可长按上方示例手动复制。'
}
</script>

<template>
  <template v-if="steps.length">
    <section class="task-card">
      <div class="task-line">
        <strong>{{ current ? '当前步骤' : done === steps.length ? '全部步骤已完成' : '等待下一步' }}</strong>
        <span class="task-status">已完成 {{ done }} / {{ steps.length }}</span>
      </div>
      <p v-if="current" class="task-text">{{ current.step }}</p>
      <progress aria-label="已完成步骤" :value="done" :max="steps.length" />
    </section>
    <details open>
      <summary tabindex="0">全部步骤</summary>
      <ol>
        <li
          v-for="(step, index) in steps"
          :key="index"
          :aria-current="step.status === 'inProgress' ? 'step' : undefined"
        >
          <span class="step-index">{{ step.status === 'completed' ? '✓' : index + 1 }}</span>
          <span class="task-text">{{ step.step }}</span>
          <small>{{ statuses[step.status] ?? step.status }}</small>
        </li>
      </ol>
    </details>
    <p class="muted">这里显示 Codex 最近上报的步骤。点「刷新」查看变化，要调整计划请回到对话说明。</p>
  </template>
  <template v-else>
    <section class="task-card">
      <strong>还没有收到计划步骤</strong>
      <p>这里能看到 Codex 正在做哪一步、还有哪些待办。普通文字回复不会自动变成步骤清单。</p>
    </section>
    <strong>如何让 Codex 列出计划？</strong>
    <p class="muted">把下面的示例发到当前对话。Codex 使用计划工具后，刷新这里查看。</p>
    <p class="task-sample" dir="auto">{{ example }}</p>
    <button type="button" class="primary" @click="copyExample">复制计划示例</button>
    <p class="muted" role="status">{{ notice || '只复制文字，保留原有草稿。' }}</p>
  </template>
</template>
<style scoped>
.task-card .task-text {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  overflow: hidden;
}
progress {
  width: 100%;
  height: 10px;
  accent-color: var(--chat-link);
}
summary {
  font-weight: 600;
  cursor: pointer;
  line-height: 44px;
}
ol {
  margin: 0;
  padding: 0;
}
li {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid var(--border);
}
.step-index {
  line-height: 24px;
  border-radius: 50%;
  text-align: center;
  background: var(--surface-soft);
}
small {
  color: var(--muted);
}
[aria-current='step'],
[aria-current='step'] small {
  color: var(--chat-link);
  font-weight: 650;
}
[aria-current='step'] .step-index {
  background: var(--chat-link);
  color: var(--dialog-bg);
}
</style>
