import type { Question } from './session'

export function allowsCustom(q: Question) {
  return Boolean(q.isOther || !q.options?.length)
}
export function validAnswer(q: Question, value?: string) {
  return (
    !!value?.trim() &&
    value.length <= 8000 &&
    (allowsCustom(q) || !!q.options?.some((o) => o.label === value))
  )
}

// Both blocking and asynchronous responses require exactly one answer per
// issued question. Preserve the entered text, including intentional spaces.
export function assembleAnswers(questions: Question[], values: Record<string, string>) {
  if (!questions.length || !questions.every((q) => validAnswer(q, values[q.id]))) return null
  return Object.fromEntries(questions.map((q) => [q.id, [values[q.id]]]))
}
