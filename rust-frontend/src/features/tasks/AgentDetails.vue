<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import type { SessionDetails, HistoryPage } from '../../domain/session'
type Agent = SessionDetails['children'][number]
const props = defineProps<{
  data?: SessionDetails
  child?: Agent
  history?: HistoryPage
  busy: boolean
}>()
const emit = defineEmits<{ show: [agent?: Agent]; earlier: [cursor: string] }>()
const historyOpen = ref(false)
const back = useTemplateRef<HTMLButtonElement>('back')
const rows = useTemplateRef<HTMLButtonElement[]>('rows')
let listTop = 0

async function visit(event: Event, agent?: Agent) {
  const prior = props.child?.id
  const body = (event.currentTarget as HTMLElement).closest('.progress-body')
  if (agent) listTop = body?.scrollTop ?? 0
  emit('show', agent)
  await nextTick()
  if (!body?.isConnected || props.child?.id !== agent?.id) return
  // The child can be much shorter than its parent. Restore only a retained
  // list, never a row discarded after a failed authorization check.
  const target = agent ? back.value : rows.value?.find((row) => row.value === prior)
  if (!target) return
  target.focus({ preventScroll: true })
  body.scrollTop = agent ? 0 : listTop
}

const agents = computed(() => {
  const active: Agent[] = []
  const other: Agent[] = []
  const past: Agent[] = []
  // Only a native notLoaded status is enough to hide a row by default.
  for (const agent of props.data?.children ?? []) {
    if (agent.status === 'active') active.push(agent)
    else if (agent.status === 'notLoaded') past.push(agent)
    else other.push(agent)
  }
  return { active: active.length, groups: { section: active.concat(other), details: past } }
})
const statuses: Record<string, string> = {
  active: '活跃',
  idle: '空闲',
  notLoaded: '未加载',
  systemError: '异常',
}
</script>
<template>
  <template v-if="child">
    <div class="task-line">
      <button ref="back" class="outline" type="button" @click="visit($event)">返回子智能体</button>
      <span class="muted">只读对话</span>
    </div>
    <button
      v-if="history?.nextCursor"
      class="outline"
      :disabled="busy"
      @click="emit('earlier', history.nextCursor)"
    >
      加载更早消息
    </button>
    <p v-if="history && !history.turns.length && !busy">暂无可显示的消息</p>
    <section v-for="turn in history?.turns" :key="turn.id">
      <article v-for="item in turn.items" :key="item.id">
        <strong>{{ item.type === 'userMessage' ? '用户' : child.title }}</strong>
        <p class="task-text">{{ item.text }}</p>
        <small v-if="item.truncatedText">内容已截断</small>
      </article>
      <p v-if="turn.failureMessage" class="error">{{ turn.failureMessage }}</p>
    </section>
  </template>
  <template v-else-if="data">
    <p v-if="!data.hasChildren">当前后台无法提供子智能体信息。</p>
    <p v-else-if="!data.children.length">暂无子智能体。分派任务后可查看状态和只读对话。</p>
    <template v-else>
      <div class="task-line">
        <strong>当前智能体 · {{ agents.groups.section.length }}</strong>
        <span class="task-status">{{ agents.active }} 个活跃</span>
      </div>
      <small class="muted">点击查看只读对话</small>
      <template v-for="(items, tag) in agents.groups" :key="tag">
        <component
          :is="tag"
          v-if="items.length"
          :open="tag === 'details' && historyOpen"
          @toggle="historyOpen = ($event.target as HTMLDetailsElement).open"
        >
          <summary v-if="tag === 'details'" tabindex="0">历史记录 · {{ items.length }}</summary>
          <button
            v-for="agent in items"
            :key="agent.id"
            ref="rows"
            :value="agent.id"
            type="button"
            class="outline agent-row"
            :disabled="busy"
            @click="visit($event, agent)"
          >
            <span class="agent-name" :title="agent.title"
              >{{ agent.title }}<small v-if="agent.role" class="muted"> · {{ agent.role }}</small></span
            >
            <span>{{ statuses[agent.status ?? ''] ?? agent.status ?? '未知' }} ›</span>
          </button>
        </component>
      </template>
      <small v-if="data.moreChildren">仅显示首批可核验记录。</small>
    </template>
  </template>
</template>
