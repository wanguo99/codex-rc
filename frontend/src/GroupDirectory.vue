<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { GroupEntry } from './sessionGroups'
import { UNGROUPED } from './preferences'

const props = defineProps<{
  entries: GroupEntry[]
  mode: 'manage' | 'move'
  targetTitle?: string
  currentGroup?: string
  canCreate: boolean
}>()
const emit = defineEmits<{
  close: []
  create: []
  edit: [id: string]
  reorder: [id: string, direction: number]
  move: [id: string]
  autoGroup: []
}>()
const query = ref('')
const input = ref<HTMLInputElement | null>(null)
const closeButton = ref<HTMLButtonElement | null>(null)
const visible = computed(() =>
  props.entries.filter((entry) =>
    entry.label.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase()),
  ),
)
const named = computed(() => props.entries.filter((entry) => entry.id !== UNGROUPED))
onMounted(() => {
  if (window.matchMedia('(pointer: fine)').matches) input.value?.focus()
  else closeButton.value?.focus({ preventScroll: true })
})
function index(id: string) {
  return named.value.findIndex((entry) => entry.id === id)
}
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section
      class="dialog group-directory"
      role="dialog"
      aria-modal="true"
      :aria-label="mode === 'move' ? '移动到分组' : '分组管理'"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <header class="dialog-header">
        <div class="directory-heading">
          <p class="eyebrow">{{ mode === 'move' ? 'MOVE SESSION' : 'GROUP DIRECTORY' }}</p>
          <h2>{{ mode === 'move' ? '移动到分组' : '分组管理' }}</h2>
          <p v-if="mode === 'move'" class="muted small" :title="targetTitle">{{ targetTitle }}</p>
          <p v-else class="muted small">{{ named.length }} 个自定义分组 · 空分组仅在此显示</p>
        </div>
        <button
          ref="closeButton"
          class="dialog-close icon-btn"
          aria-label="关闭分组窗口"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body directory-body">
        <input
          ref="input"
          v-model="query"
          class="directory-search"
          aria-label="搜索分组"
          placeholder="搜索分组名称"
        />
        <div class="directory-list">
          <template v-for="entry in visible" :key="entry.id">
            <button
              v-if="mode === 'move'"
              class="directory-row directory-choice"
              :class="{ active: currentGroup === entry.id }"
              :disabled="currentGroup === entry.id"
              @click="emit('move', entry.id)"
            >
              <svg
                class="directory-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                aria-hidden="true"
              >
                <path
                  d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"
                  stroke-linejoin="round"
                />
              </svg>
              <span class="directory-info"
                ><strong :title="entry.label">{{ entry.label }}</strong
                ><small
                  >{{ entry.count }} 个已加载会话<span v-if="entry.hiddenCount">
                    · {{ entry.hiddenCount }} 隐藏</span
                  ></small
                ></span
              >
              <span v-if="currentGroup === entry.id" class="directory-current">当前分组 ✓</span>
              <span v-else class="directory-arrow" aria-hidden="true">›</span>
            </button>
            <div v-else class="directory-row" :class="{ 'managed-folder': entry.id !== UNGROUPED }">
              <svg
                class="directory-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.6"
                aria-hidden="true"
              >
                <path
                  d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"
                  stroke-linejoin="round"
                />
              </svg>
              <span class="directory-info"
                ><strong :title="entry.label">{{ entry.label }}</strong
                ><small
                  >{{ entry.count }} 个已加载会话<span v-if="entry.hiddenCount">
                    · {{ entry.hiddenCount }} 隐藏</span
                  ><span v-if="entry.pendingCount"> · {{ entry.pendingCount }} 待处理</span></small
                ></span
              >
              <div v-if="entry.id !== UNGROUPED" class="directory-actions">
                <button
                  class="outline"
                  :aria-label="'上移分组 ' + entry.label"
                  :disabled="index(entry.id) <= 0"
                  @click="emit('reorder', entry.id, -1)"
                >
                  ↑
                </button>
                <button
                  class="outline"
                  :aria-label="'下移分组 ' + entry.label"
                  :disabled="index(entry.id) >= named.length - 1"
                  @click="emit('reorder', entry.id, 1)"
                >
                  ↓
                </button>
                <button
                  class="outline"
                  :aria-label="'编辑分组 ' + entry.label"
                  @click="emit('edit', entry.id)"
                >
                  编辑
                </button>
              </div>
              <small v-else class="muted">默认</small>
            </div>
          </template>
          <p v-if="!visible.length" class="muted directory-empty">没有匹配的分组。</p>
        </div>
        <p v-if="mode === 'manage'" class="muted small">
          可写共享偏好时同步分组顺序；折叠状态保留在本设备。删除分组只取消归属，不删除会话。
        </p>
        <div class="directory-footer">
          <button
            v-if="mode === 'manage'"
            class="outline"
            title="按项目整理未分组会话"
            @click="emit('autoGroup')"
          >
            按项目整理
          </button>
          <button class="primary" :disabled="!canCreate" @click="emit('create')">
            {{ mode === 'move' ? '＋ 新建分组并移动' : '＋ 新建分组' }}
          </button>
        </div>
      </div>
    </section>
  </div>
</template>
<style scoped>
.group-directory {
  width: min(94vw, 520px);
}
.directory-heading {
  min-width: 0;
}
.directory-heading p {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.directory-body {
  display: grid;
  gap: 12px;
}
.directory-search {
  width: 100%;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--panel);
  color: var(--text);
}
.directory-list {
  max-height: min(48vh, 420px);
  overflow: auto;
  display: grid;
  gap: 5px;
}
.directory-row {
  min-width: 0;
  display: flex;
  align-items: center;
  text-align: left;
  gap: 10px;
  padding: 10px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 8px;
}
.directory-choice {
  width: 100%;
  color: var(--text);
  cursor: pointer;
}
.directory-choice:hover:not(:disabled) {
  border-color: var(--accent);
}
.directory-choice.active {
  opacity: 1;
  cursor: default;
  border-color: var(--chat-agent-border);
}
.directory-icon {
  width: 21px;
  height: 21px;
  color: var(--muted);
  flex: none;
}
.directory-info {
  min-width: 0;
  flex: 1;
  display: grid;
  gap: 4px;
}
.directory-info strong {
  overflow-wrap: anywhere;
  white-space: normal;
  line-height: 1.35;
  font-size: 14px;
}
.directory-info small {
  color: var(--muted);
  font-size: 11px;
}
.directory-current,
.directory-arrow {
  flex: none;
  color: var(--muted);
  font-size: 12px;
}
.directory-actions {
  display: flex;
  gap: 4px;
  flex: none;
}
.directory-actions button {
  padding: 6px 7px;
  font-size: 12px;
}
.directory-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
.directory-empty {
  padding: 16px;
  text-align: center;
}
@media (max-width: 420px) {
  .managed-folder {
    display: grid;
    grid-template-columns: 21px minmax(0, 1fr);
  }
  .managed-folder .directory-actions {
    grid-column: 2;
    justify-self: end;
  }
  .directory-actions {
    gap: 3px;
  }
  .directory-row {
    gap: 6px;
    padding: 8px;
  }
  .directory-actions button {
    padding: 6px;
  }
}
</style>
