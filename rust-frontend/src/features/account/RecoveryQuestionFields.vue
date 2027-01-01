<script setup lang="ts">
import type { RecoveryQuestion } from '../../ports/account'
import { recoveryQuestions } from './recovery'

const question = defineModel<RecoveryQuestion | ''>('question', { required: true })
const answer = defineModel<string>('answer', { required: true })
</script>
<template>
  <label>
    <span id="recovery-question-label">辅助问题</span>
    <select v-model="question" aria-labelledby="recovery-question-label" required>
      <option value="" disabled>选择一个问题</option>
      <option v-for="(label, value) in recoveryQuestions" :key="value" :value="value">{{ label }}</option>
    </select>
  </label>
  <label>
    找回答案
    <input v-model="answer" type="password" autocomplete="off" required minlength="20" maxlength="256" />
  </label>
</template>
