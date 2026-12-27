import { defineAsyncComponent } from 'vue'
export { usePersonalPreferences } from './usePersonalPreferences'
export { useWorkspaceAppearance } from './useWorkspaceAppearance'
export { useServiceUpdates } from './useServiceUpdates'
export { default as UpdateProgress } from './UpdateProgress.vue'
export const SettingsDialog = defineAsyncComponent(() => import('./SettingsDialog.vue'))
