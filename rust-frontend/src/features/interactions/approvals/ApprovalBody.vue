<script setup lang="ts">
import { computed } from 'vue'
import ApprovalText from './ApprovalText.vue'
import { APPROVAL_EAGER_TEXT_CHARS } from '../../../domain/interactionWindows'
import type { Pending } from '../../../domain/session'

const props = defineProps<{ request: Pending }>()
// This component is mounted only when an approval detail is explicitly opened.
const networkText = computed(() =>
  props.request.networkContext ? JSON.stringify(props.request.networkContext, null, 2) : '',
)
const permissionText = computed(() =>
  props.request.permissions ? JSON.stringify(props.request.permissions, null, 2) : '',
)
</script>

<template>
  <div class="request-full-body">
    <p v-if="request.environmentId" class="mono muted small">执行环境：{{ request.environmentId }}</p>
    <p v-if="request.grantRoot" class="mono small">请求写入范围：{{ request.grantRoot }}</p>
    <p v-if="request.reason && request.reason.length <= APPROVAL_EAGER_TEXT_CHARS" class="request-reason">
      {{ request.reason }}
    </p>
    <ApprovalText v-else-if="request.reason" :text="request.reason" label="原因" />
    <p v-if="request.cwd" class="mono muted small">{{ request.cwd }}</p>
    <ApprovalText v-if="request.command" :text="request.command" label="命令" />
    <ApprovalText v-if="networkText" :text="networkText" label="网络访问上下文" />
    <ApprovalText v-if="permissionText" :text="permissionText" label="权限申请" />
    <div v-if="request.fileChanges" class="request-files">
      <b>待修改文件</b>
      <ApprovalText :text="request.fileChanges" label="文件变更" />
    </div>
    <div v-if="request.diff" class="request-files">
      <b>修改 Diff</b>
      <ApprovalText :text="request.diff" label="Diff" />
    </div>
  </div>
</template>
