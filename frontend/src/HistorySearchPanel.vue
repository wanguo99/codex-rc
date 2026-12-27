<script setup lang="ts">
import { useTemplateRef, watch } from 'vue'
import MessageTimestamp from './MessageTimestamp.vue'
import { messageKey } from './messageSearch'
import { restoreLostFocus } from './shared/accessibility/dialogFocus'
import WorkspaceModal from './shared/ui/WorkspaceModal.vue'
import { useHistorySearch, type HistorySearchOptions } from './features/conversation'
const props = defineProps<HistorySearchOptions>()
const emit = defineEmits<{ close: []; locate: [turnId: string, itemId: string, query: string] }>()
const {
  query,
  searched,
  matches,
  scanned,
  partial,
  cursor,
  busy,
  error,
  complete,
  preview,
  canLocate,
  closePreview,
  stop,
  search,
  read,
} = useHistorySearch(props)
// A disabled search button or a removed preview can strand focus on the body.
// Keep Escape local to this dialog without reopening a touch keyboard.
const dismiss = useTemplateRef<HTMLButtonElement>('dismiss')
watch(
  [busy, preview, () => props.connected],
  () => {
    const button = dismiss.value
    const focus = document.activeElement
    // Some engines blur a disabled button only after Vue's update completes.
    if (focus?.matches(':disabled') && button?.closest('[role="dialog"]')?.contains(focus))
      button.focus({ preventScroll: true })
    else restoreLostFocus(button)
  },
  { flush: 'post' },
)
</script>
<template>
  <WorkspaceModal label="搜索会话历史" :return-to="returnTo" @close="emit('close')">
    <header class="dialog-header">
      <div>
        <h2>搜索会话历史</h2>
        <p class="muted small">仅当前会话；逐页读取，不建立全文索引。</p>
      </div>
      <button ref="dismiss" class="dialog-close icon-btn" aria-label="关闭历史搜索" @click="emit('close')">
        ×
      </button>
    </header>
    <div class="dialog-body">
      <div class="history-search-controls">
        <input
          v-model="query"
          maxlength="300"
          aria-label="历史搜索词"
          placeholder="搜索更早的文字消息"
        /><button class="primary" :disabled="busy || !connected || !query.trim()" @click="search()">
          开始搜索</button
        ><button v-if="busy" class="outline" @click="stop">停止</button>
      </div>
      <p class="muted small" role="status">
        已扫描 {{ scanned }} 项，匹配 {{ matches.length }} 条{{ complete ? ' · 已结束' : '' }}。<span
          v-if="partial"
        >
          {{ partial }} 项过长，仅匹配前 100000 字。</span
        >
      </p>
      <p v-if="error" class="error">{{ error }}</p>
      <div class="history-search-results">
        <article v-for="item in matches" :key="messageKey(item.turnId, item.itemId)">
          <div class="muted small">
            {{ item.role === 'user' ? '你' : 'Codex' }}
            <MessageTimestamp :started-at-ms="item.startedAtMs" :completed-at-ms="item.completedAtMs" />
          </div>
          <p>{{ item.excerpt }}</p>
          <button class="outline" @click="read(item)">查看原消息</button>
          <button
            class="outline"
            :disabled="!canLocate(item)"
            @click="emit('locate', item.turnId, item.itemId, searched)"
          >
            {{ canLocate(item) ? '定位已加载消息' : '当前聊天页无此匹配' }}
          </button>
        </article>
      </div>
      <button
        v-if="cursor && !complete"
        class="outline"
        :disabled="busy || !connected || query.trim() !== searched"
        @click="search(true)"
      >
        继续搜索更早历史
      </button>
      <div v-if="preview" class="history-search-preview">
        <header>
          <strong>原消息（独立阅读，不改变当前历史）</strong
          ><button class="outline" @click="closePreview">关闭</button>
        </header>
        <pre>{{ preview.text }}</pre>
        <button v-if="preview.next != null" class="outline" @click="read(preview.target, true)">
          加载更多原文
        </button>
      </div>
    </div>
  </WorkspaceModal>
</template>
<style scoped>
.history-search-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.history-search-controls input {
  flex: 1;
  min-width: 160px;
}
.history-search-results {
  max-height: 36vh;
  overflow: auto;
  display: grid;
  gap: 8px;
}
.history-search-results article {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px;
  overflow-wrap: anywhere;
}
.history-search-preview {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px;
}
.history-search-preview header {
  display: flex;
  justify-content: space-between;
  gap: 6px;
}
.history-search-preview pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 28vh;
  overflow: auto;
}
</style>
