<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { copyText } from './clipboard'
const props = defineProps<{ rows: string[][]; header: boolean; truncated: boolean }>()
const emit = defineEmits<{ close: [] }>()
const closeButton = ref<HTMLButtonElement | null>(null)
const copied = ref(false)
onMounted(() => closeButton.value?.focus())
async function copyTable() {
  // Prevent spreadsheet formula interpretation during TSV paste.
  const cell = (value: string) => {
    const text = value.replace(/[\t\r\n]+/g, ' ')
    return /^[\s]*[=+\-@]/.test(text) ? "'" + text : text
  }
  copied.value = await copyText(props.rows.map((row) => row.map(cell).join('\t')).join('\n'))
}
</script>
<template>
  <Teleport to="body">
    <div class="modal-scrim" @click.self="emit('close')">
      <section
        class="dialog table-reader"
        role="dialog"
        aria-modal="true"
        aria-label="表格阅读"
        @keydown.esc.stop.prevent="emit('close')"
      >
        <header class="dialog-header">
          <div>
            <h2>表格阅读</h2>
            <p class="muted small">已加载表格快照 · {{ rows.length }} 行</p>
          </div>
          <button
            ref="closeButton"
            class="dialog-close icon-btn"
            aria-label="关闭表格阅读"
            @click="emit('close')"
          >
            ×
          </button>
        </header>
        <div class="dialog-body">
          <p v-if="truncated" class="muted small">表格过长，此处仅展示前 1000 行。</p>
          <button class="outline" @click="copyTable">{{ copied ? '已复制 TSV' : '复制表格 TSV' }}</button>
          <div class="table-reader-scroll" role="region" aria-label="表格，可双向滚动" tabindex="0">
            <table>
              <thead v-if="header && rows.length">
                <tr>
                  <th v-for="(cell, i) in rows[0]" :key="i" scope="col">{{ cell }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, i) in header ? rows.slice(1) : rows" :key="i">
                  <td v-for="(cell, j) in row" :key="j">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>
<style scoped>
.table-reader {
  width: min(94vw, 1100px);
  max-width: 1100px;
}
.table-reader-scroll {
  max-height: 58vh;
  overflow: auto;
  border: 1px solid var(--border);
  margin-top: 10px;
}
.table-reader table {
  border-collapse: separate;
  border-spacing: 0;
  width: max-content;
  min-width: 100%;
}
.table-reader th,
.table-reader td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  border-right: 1px solid var(--border);
  max-width: 360px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.table-reader th {
  position: sticky;
  top: 0;
  background: var(--surface-soft);
  z-index: 1;
  text-align: left;
}
</style>
