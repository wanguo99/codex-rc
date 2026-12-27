import type { Turn } from '../../domain/session'
import { composerText } from '../../domain/composer'

export const INPUT_HISTORY_LIMIT = 10

// Use the authorised transcript rather than a second persistent prompt store.
export function recentInputs(turns: Turn[], confirmed: string[] = []): string[] {
  const result = mergeInputHistory([...confirmed].reverse(), [])
  for (let t = turns.length - 1; t >= 0 && result.length < INPUT_HISTORY_LIMIT; t--) {
    const items = turns[t].items
    for (let i = items.length - 1; i >= 0 && result.length < INPUT_HISTORY_LIMIT; i--) {
      const item = items[i]
      if (item.type !== 'userMessage' || item.truncatedText) continue
      const { text, valid } = composerText(item.text ?? '')
      if (
        // A rendered attachment marker isn't a replayable text input.
        /(?:^|\n)\[(?:image|localImage|skill|mention|附件)\](?:\n|$)/.test(text) ||
        !valid ||
        result.includes(text)
      )
        continue
      result.push(text)
    }
  }
  return result
}

export function mergeInputHistory(newer: readonly string[], older: readonly string[]): string[] {
  const result: string[] = []
  for (const value of [...newer, ...older]) {
    const { text, valid } = composerText(value)
    if (!valid || result.includes(text)) continue
    result.push(text)
    if (result.length === INPUT_HISTORY_LIMIT) break
  }
  return result
}

type Page = { turns: Turn[]; nextCursor?: string | null }

// Fetch only on explicit history navigation, without changing the chat's
// pagination or reading position. Limit native reads even on a long turn.
export async function extendInputs(
  initial: readonly string[],
  cursor: string | null,
  read: (cursor: string, signal: AbortSignal) => Promise<Page>,
  signal: AbortSignal,
) {
  let entries = [...initial]
  const visited = new Set<string>()
  for (let page = 0; cursor && page < 4 && entries.length < INPUT_HISTORY_LIMIT; page++) {
    if (signal.aborted || visited.has(cursor)) break
    visited.add(cursor)
    const data = await read(cursor, signal)
    if (signal.aborted) break
    entries = mergeInputHistory(entries, recentInputs(data.turns))
    cursor = data.nextCursor ?? null
  }
  return entries
}
