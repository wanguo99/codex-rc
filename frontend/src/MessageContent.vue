<script setup lang="ts">
import { defineAsyncComponent, useTemplateRef } from 'vue'
import TableReader from './TableReader.vue'
import { useMarkdownView } from './features/conversation'

const FlowchartPreview = defineAsyncComponent(() => import('./FlowchartPreview.vue'))
const props = defineProps<{ text: string; streaming?: boolean }>()
const { blocks, charts, reader, handleClick, closeTable } = useMarkdownView(
  props,
  useTemplateRef<HTMLElement>('root'),
)
</script>
<template>
  <div ref="root" class="markdown-body" @click="handleClick">
    <div v-for="(block, index) in blocks" :key="index" class="markdown-block" v-html="block.html"></div>
  </div>
  <FlowchartPreview v-for="chart in charts" :key="chart.key" :target="chart.target" />
  <TableReader v-if="reader" v-bind="reader" @close="closeTable" />
</template>
