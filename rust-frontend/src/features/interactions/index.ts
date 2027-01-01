import { defineAsyncComponent, h } from 'vue'

export { useSessionInteractions, type PendingRow } from './useSessionInteractions'
export { default as InteractionDock } from './InteractionDock.vue'

// The default dock remains synchronous. Load the alternate view only while
// an authorized session with a pending request is actually in inline mode.
export const InteractionCenter = defineAsyncComponent({
  loader: () => import('./InteractionCenter.vue'),
  loadingComponent: () => h('p', { class: 'muted', role: 'status' }, '正在核对请求…'),
  errorComponent: () => h('p', { class: 'error', role: 'alert' }, '待处理交互加载失败，请刷新页面后重试。'),
})
