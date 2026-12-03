<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Answer, Pending, Question } from './types'
const props = defineProps<{ request: Pending; disabled: boolean; index?: number; total?: number }>()
const emit = defineEmits<{ answer: [Answer] }>()
const collapsed = ref(false)
function defaultChoice() {
  return !props.request.contextIncomplete && props.request.options.includes('accept') ? 'accept' : ''
}
const selectedOption = ref(defaultChoice())
const choice = computed(() => props.request.options.indexOf(selectedOption.value))
watch(
  () => [props.request.options.join(','), props.request.contextIncomplete],
  () => {
    if (
      !props.request.options.includes(selectedOption.value) ||
      (props.request.contextIncomplete && selectedOption.value === 'accept')
    ) {
      selectedOption.value = defaultChoice()
    }
  },
)
const values = ref<Record<string, string>>({})
const selections = ref<Record<string, number>>({})
const labels: Record<string, string> = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}
const ready = computed(() => !props.disabled && !props.request.submitted)
const allAnswered = computed(() =>
  (props.request.questions ?? []).every((q) => Boolean(values.value[q.id]?.trim())),
)
function optionsKey(e: KeyboardEvent) {
  if (!ready.value || !props.request.options.length || e.isComposing) return
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    e.stopPropagation()
    const index =
      choice.value < 0
        ? e.key === 'ArrowDown'
          ? 0
          : props.request.options.length - 1
        : (choice.value + (e.key === 'ArrowDown' ? 1 : -1) + props.request.options.length) %
          props.request.options.length
    selectedOption.value = props.request.options[index]
    const group = e.currentTarget as HTMLElement
    group.querySelectorAll<HTMLElement>('button.option')[index]?.focus({ preventScroll: true })
  } else if (e.key === 'Enter') {
    e.preventDefault()
    e.stopPropagation()
    if (!e.repeat && choice.value >= 0) choose(selectedOption.value)
  }
}
function choose(v: string) {
  if (ready.value && props.request.options.includes(v)) emit('answer', { choice: v })
}
function select(q: Question, i: number) {
  selections.value[q.id] = i
  values.value[q.id] = q.options?.[i]?.label ?? ''
}
function questionKey(e: KeyboardEvent, q: Question) {
  if (!ready.value || !q.options?.length || e.target instanceof HTMLInputElement) return
  const current = selections.value[q.id] ?? -1
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    e.stopPropagation()
    select(
      q,
      current < 0
        ? e.key === 'ArrowDown'
          ? 0
          : q.options.length - 1
        : (current + (e.key === 'ArrowDown' ? 1 : -1) + q.options.length) % q.options.length,
    )
  } else if (e.key === 'Enter' && allAnswered.value) {
    e.preventDefault()
    e.stopPropagation()
    submitQuestions()
  }
}
function submitQuestions() {
  if (!ready.value || !allAnswered.value) return
  emit('answer', {
    answers: Object.fromEntries((props.request.questions ?? []).map((q) => [q.id, [values.value[q.id]]])),
  })
}
</script>
<template>
  <section class="request-card" :class="{ submitted: request.submitted }">
    <div class="request-heading">
      <span class="red-dot"></span><strong>{{ request.title }}</strong
      ><span class="request-caption">{{ request.submitted ? '已提交，等待确认' : '等待你的处理' }}</span>
      <button
        v-if="(total ?? 0) > 1 || collapsed"
        class="outline"
        :aria-expanded="!collapsed"
        @click="collapsed = !collapsed"
      >
        {{ collapsed ? '展开请求' : '折叠请求' }}
      </button>
    </div>
    <div v-show="!collapsed">
      <p v-if="request.contextIncomplete" class="error">
        {{
          request.contextIssue === 'oversize'
            ? '审批内容超过完整展示上限，请在原终端核对后处理。'
            : request.contextIssue === 'unsupported'
              ? '此类审批暂不支持远程处理，请在原终端核对。'
              : '尚未取得完整审批上下文，请稍后刷新或在原终端核对。'
        }}
      </p>
      <p v-if="request.environmentId" class="mono muted small">执行环境：{{ request.environmentId }}</p>
      <p v-if="request.grantRoot" class="mono small">请求写入范围：{{ request.grantRoot }}</p>
      <p v-if="request.reason" class="request-reason">{{ request.reason }}</p>
      <p v-if="request.cwd" class="mono muted small">{{ request.cwd }}</p>
      <pre v-if="request.command" class="request-code">{{ request.command }}</pre>
      <pre v-if="request.networkContext" class="request-code">{{
        JSON.stringify(request.networkContext, null, 2)
      }}</pre>
      <pre v-if="request.permissions" class="request-code">{{
        JSON.stringify(request.permissions, null, 2)
      }}</pre>
      <div v-if="request.fileChanges" class="request-files">
        <b>待修改文件</b>
        <pre class="request-code">{{ request.fileChanges }}</pre>
      </div>
      <details v-if="request.diff" class="request-diff">
        <summary>查看修改 Diff</summary>
        <pre class="request-code">{{ request.diff }}</pre>
      </details>
      <div
        v-if="request.options.length"
        class="option-list"
        tabindex="0"
        role="group"
        aria-label="审批选项"
        @keydown="optionsKey"
      >
        <button
          v-for="(option, i) in request.options"
          :key="option"
          class="option"
          :class="{ chosen: choice === i }"
          :disabled="!ready"
          @focus="selectedOption = option"
          @click="choose(option)"
        >
          <span class="option-indicator">{{ choice === i ? '›' : '' }}</span><span>{{
            labels[option] ?? option
          }}</span
          ><span v-if="choice === i" class="keycap">↵</span>
        </button>
        <small class="muted">↑ ↓ 选择 · Enter 确认</small>
      </div>
      <div v-if="request.questions?.length" class="question-list">
        <div
          v-for="q in request.questions"
          :key="q.id"
          class="question"
          tabindex="0"
          @keydown="questionKey($event, q)"
        >
          <div class="muted small">{{ q.header }}</div>
          <p>{{ q.question }}</p>
          <button
            v-for="(o, i) in q.options ?? []"
            :key="o.label"
            class="option question-option"
            :class="{ chosen: values[q.id] === o.label }"
            :disabled="!ready"
            @click="select(q, i)"
          >
            <span class="option-indicator">{{ values[q.id] === o.label ? '●' : '○' }}</span><span
              ><b>{{ o.label }}</b
              ><small>{{ o.description }}</small></span
            >
          </button>
          <input
            v-if="q.isOther || !q.options?.length"
            v-model="values[q.id]"
            :type="q.isSecret ? 'password' : 'text'"
            :disabled="!ready"
            placeholder="输入答案"
            @keydown.enter.prevent="submitQuestions"
            autocomplete="off"
          />
        </div>
        <button class="primary" :disabled="!ready || !allAnswered" @click="submitQuestions">提交答案</button>
      </div>
    </div>
  </section>
</template>
