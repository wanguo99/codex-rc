<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ThreadSummary } from './types'
import type { Group } from './preferences'
import { MAX_BATCH, type BatchAction } from './sessionSelection'
const props = defineProps<{ threads: ThreadSummary[]; groups: Group[]; scope: string; restricted: boolean }>()
const emit = defineEmits<{ close: []; apply: [ids: string[], action: BatchAction, group: string] }>()
const chosen = ref<string[]>([]),
  source = ref(''),
  query = ref(''),
  order = ref('latest'),
  action = ref<BatchAction>('pin'),
  group = ref('ungrouped')
const sources = computed(() => [...new Set(props.threads.map((t) => t.source))])
const filtered = computed(() =>
  props.threads
    .filter(
      (t) =>
        (!source.value || t.source === source.value) &&
        (t.title + ' ' + t.cwd + ' ' + t.id)
          .toLocaleLowerCase()
          .includes(query.value.trim().toLocaleLowerCase()),
    )
    .sort((a, b) => (order.value === 'oldest' ? a.updatedAt - b.updatedAt : b.updatedAt - a.updatedAt)),
)
watch(filtered, (list) => {
  const ids = new Set(list.map((t) => t.id))
  chosen.value = chosen.value.filter((id) => ids.has(id))
})
function apply() {
  emit('apply', chosen.value, action.value, group.value)
}
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section class="dialog session-library" role="dialog" aria-modal="true" aria-label="批量整理会话">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">SESSION LIBRARY</p>
          <h2>批量整理会话</h2>
          <p class="muted small">{{ scope }} · 仅修改组织偏好{{ restricted ? '（测试范围，本机）' : '' }}</p>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭批量整理" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body">
        <div class="library-controls">
          <input v-model="query" aria-label="筛选整理会话" placeholder="标题、项目、ID" />
          <select v-model="source" aria-label="筛选会话来源">
            <option value="">全部来源</option>
            <option v-for="s in sources" :key="s" :value="s">{{ s }}</option>
          </select>
          <select v-model="order" aria-label="会话排序">
            <option value="latest">最近活动</option>
            <option value="oldest">最早活动</option>
          </select>
        </div>
        <div class="library-controls">
          <button class="outline" @click="chosen = filtered.slice(0, MAX_BATCH).map((t) => t.id)">
            选择当前列表（最多 100）</button
          ><button class="outline" @click="chosen = []">清空选择</button
          ><span class="muted small" role="status">已选 {{ chosen.length }} / {{ filtered.length }}</span>
        </div>
        <div class="library-rows">
          <label v-for="t in filtered" :key="t.id" class="library-row"
            ><input
              type="checkbox"
              v-model="chosen"
              :value="t.id"
              :disabled="chosen.length >= MAX_BATCH && !chosen.includes(t.id)" /><span
              ><b>{{ t.title }}</b
              ><small>{{ t.cwd }} · {{ t.source }} · {{ t.status }}</small></span
            ><span v-if="t.needsAttention" class="red-dot" aria-label="等待交互"></span
          ></label>
          <p v-if="!filtered.length" class="muted">当前视图无会话。</p>
        </div>
        <div class="library-controls">
          <select v-model="action" aria-label="批量操作">
            <option value="pin">置顶</option>
            <option value="unpin">取消置顶</option>
            <option value="hide">隐藏</option>
            <option value="show">恢复显示</option>
            <option value="seen">标记已读</option>
            <option value="group">移动分组</option>
          </select>
          <select v-if="action === 'group'" v-model="group" aria-label="批量目标分组">
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.label }}</option>
          </select>
        </div>
        <p class="muted small">
          只处理当前选中的 {{ chosen.length }} 个会话，不归档、删除或执行任务；待处理红点不受影响。
        </p>
        <button class="primary" :disabled="!chosen.length" @click="apply">
          应用到 {{ chosen.length }} 个会话
        </button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.library-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin: 8px 0;
}
.library-controls input {
  flex: 1;
  min-width: 120px;
}
.library-rows {
  max-height: 38vh;
  overflow: auto;
}
.library-row {
  display: flex;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid var(--border);
  padding: 9px 3px;
  overflow-wrap: anywhere;
}
.library-row span:not(.red-dot) {
  flex: 1;
  min-width: 0;
  display: grid;
}
.library-row small {
  color: var(--muted);
}
</style>
