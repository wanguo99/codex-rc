import { defineAsyncComponent } from 'vue'

export const loadAttachmentPreview = () => import('./AttachmentPreview.vue')
export default defineAsyncComponent(loadAttachmentPreview)
