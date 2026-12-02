<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Item } from './types'
import MessageContent from './MessageContent.vue'
import { copyText } from './markdown'
const props = defineProps<{ item: Item; time?: string }>()
const copied = ref(false)
const labels: Record<string,string> = {commandExecution:'命令执行',fileChange:'文件修改',plan:'计划',mcpToolCall:'工具调用'}
const statuses: Record<string,string> = {inProgress:'执行中',completed:'已完成',failed:'失败',declined:'已拒绝',interrupted:'已中断',pending:'等待中'}
const status = computed(() => statuses[props.item.status ?? ''] ?? props.item.status ?? '')
const diffLines = computed(() => (props.item.output ?? '').split('\n'))
async function copy() {
  copied.value = await copyText(props.item.output || props.item.text || '')
  if (copied.value) window.setTimeout(() => { copied.value = false }, 1500)
}
</script>
<template>
  <div v-if="item.type==='userMessage'" class="message user">
    <div class="message-meta">你 <span>{{time}}</span><button class="copy-message" title="复制消息" @click="copy">{{copied?'已复制':'复制'}}</button></div>
    <div class="bubble">{{item.text}}</div>
  </div>
  <div v-else-if="item.type==='agentMessage'&&item.text" class="message agent">
    <div class="message-meta"><span class="mini-mark">&gt;_</span> Codex <button class="copy-message" title="复制消息" @click="copy">{{copied?'已复制':'复制'}}</button></div>
    <div class="bubble"><MessageContent :text="item.text" /></div>
  </div>
  <details v-else-if="item.type!=='agentMessage'" class="tool-item">
    <summary><span class="tool-type">{{labels[item.type]??item.type}}</span><span class="tool-preview">{{item.text}}</span><span class="tool-state" :class="{'tool-failed':item.status==='failed'||item.status==='declined'}">{{status}}</span></summary>
    <div class="tool-content"><div class="tool-details-heading"><span v-if="item.exitCode!==null&&item.exitCode!==undefined">退出码 {{item.exitCode}}</span><button class="copy-tool" @click="copy">{{copied?'已复制':'复制内容'}}</button></div>
      <pre v-if="item.text">{{item.text}}</pre>
      <MessageContent v-if="item.type==='plan'&&item.text" :text="item.text" />
      <pre v-if="item.output&&item.type==='fileChange'" class="diff-view"><template v-for="(line,i) in diffLines" :key="i"><span :class="{'diff-add':line.startsWith('+')&&!line.startsWith('+++'),'diff-delete':line.startsWith('-')&&!line.startsWith('---')}">{{line}}<br></span></template></pre>
      <pre v-else-if="item.output">{{item.output}}</pre>
    </div>
  </details>
</template>
