import { defineAsyncComponent } from 'vue'
export { usePersonalPreferences } from './usePersonalPreferences'
export { useWorkspaceAppearance } from './useWorkspaceAppearance'
export const NotificationPanel = defineAsyncComponent(() => import('./NotificationPanel.vue'))
