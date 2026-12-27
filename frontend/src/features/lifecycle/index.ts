export { useSessionManagement } from './useSessionManagement'

// Keep each explicit dialog independently loadable through the shared loader.
export const loadWorkspaceDialog = () => import('./WorkspaceDialog.vue')
export const loadLifecycleDialog = () => import('./LifecycleDialog.vue')
