<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { guardDecisionKey } from '../interactionFocus'
import type { Answer, Question } from '../../../domain/session'
import type { PendingDraft } from '../../../domain/interactionWindows'
import { allowsCustom, validAnswer, assembleAnswers } from '../../../domain/questionAnswers'
import InteractionOptions from '../InteractionOptions.vue'
import AnswerInput from './AnswerInput.vue'

const props = defineProps<{
  questions: Question[]
  batch?: Question[]
  draft?: PendingDraft
  disabled: boolean
  deferAnswer?: boolean
}>()
const emit = defineEmits<{ answer: [Answer] }>()
const localValues = ref<Record<string, string>>(Object.create(null))
const values = computed(() => props.draft?.values ?? localValues.value)
const localCandidates = ref<Record<string, string>>(Object.create(null))
const candidates = computed(() => props.draft?.candidates ?? localCandidates.value)
const questions = computed(() => props.questions)
const confirmedCount = computed(() => props.draft?.confirmed?.size ?? 0)
const submitLabel = computed(() => {
  if (props.batch) return confirmedCount.value === props.batch.length - 1 ? '提交全部答案' : '确认本题'
  return props.deferAnswer ? '排队提交' : '提交答案'
})
function questionOptions(q: Question) {
  return (q.options ?? []).map((o) => ({ value: o.label, label: o.label, description: o.description }))
}
const allAnswered = computed(
  () => questions.value.length > 0 && questions.value.every((q) => validAnswer(q, values.value[q.id])),
)
watch(
  () => JSON.stringify(questions.value.map((q) => [q.id, q.isOther, q.options?.map((o) => o.label)])),
  () => {
    for (const q of questions.value) {
      if (!q.options?.some((o) => o.label === candidates.value[q.id])) candidates.value[q.id] = ''
      if (!validAnswer(q, values.value[q.id])) delete values.value[q.id]
    }
  },
)
function select(q: Question, value: string) {
  if (props.disabled || !q.options?.some((o) => o.label === value)) return
  values.value[q.id] = value
  candidates.value[q.id] = value
  if (!props.batch && !props.deferAnswer) submitQuestions()
}
function customInput(q: Question, value: string) {
  candidates.value[q.id] = q.options?.some((o) => o.label === value) ? value : ''
}
function submitQuestions() {
  if (props.disabled || !allAnswered.value) return
  if (props.batch) {
    const { draft, batch } = props
    const current = questions.value[0]
    if (!draft || !current || draft.confirmed?.has(current.id)) return
    const remaining = batch.filter((q) => q.id !== current.id && !draft.confirmed?.has(q.id))
    if (remaining.length) {
      draft.confirmed ??= new Set()
      draft.confirmed.add(current.id)
      if (remaining.every((q) => draft.dismissed?.has(q.id))) draft.dismissed?.clear()
      return
    }
  }
  const answers = assembleAnswers(props.batch ?? questions.value, values.value)
  if (answers) emit('answer', { answers })
}
</script>
<template>
  <div class="question-list">
    <div v-if="batch" class="question-progress muted small">
      <span>已确认 {{ confirmedCount }}/{{ batch.length }} · 答完一起提交</span>
      <button
        v-if="confirmedCount"
        type="button"
        class="outline"
        aria-label="修改已确认答案"
        title="修改已确认答案"
        :disabled="disabled"
        @click="draft?.confirmed?.clear()"
      >
        修改
      </button>
    </div>
    <div v-for="q in questions" :key="q.id" class="question">
      <div class="muted small">{{ q.header }}</div>
      <p>{{ q.question }}</p>
      <InteractionOptions
        v-if="q.options?.length"
        v-model:active="candidates[q.id]"
        class="question-choice-group"
        :options="questionOptions(q)"
        :disabled="disabled"
        :answered="batch || deferAnswer ? values[q.id] : undefined"
        :label="q.question"
        @confirm="select(q, $event)"
      />
      <AnswerInput
        v-if="allowsCustom(q)"
        v-model="values[q.id]"
        :question="q"
        :disabled="disabled"
        @candidate="customInput(q, $event)"
        @confirm="submitQuestions"
      />
      <small v-else class="muted">此问题仅支持所列选项。</small>
      <button
        v-if="draft?.reusable?.[q.id] && !values[q.id]"
        class="outline"
        type="button"
        :disabled="disabled"
        @click="values[q.id] = draft.reusable[q.id]"
      >
        找回之前的答案
      </button>
    </div>
    <button
      v-if="batch || deferAnswer || questions.some(allowsCustom)"
      type="button"
      class="primary"
      :disabled="disabled || !allAnswered"
      @keydown="guardDecisionKey"
      @click="submitQuestions"
    >
      {{ submitLabel }}
    </button>
  </div>
</template>
<style scoped>
.question-progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px;
}
</style>
