import { defineAsyncComponent } from 'vue'

export { useOperationHistory } from './operationHistory'
export const OperationHistoryPanel = defineAsyncComponent(() => import('./OperationHistoryPanel.vue'))
