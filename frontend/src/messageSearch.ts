import type { Turn } from './types'

export interface MessageMatch {
  turnId: string
  itemId: string
  key: string
}

export const messageKey = (turnId: string, itemId: string) => JSON.stringify([turnId, itemId])

// Literal matching only (not user regex), restricted to already loaded chat text.
export function findMessages(turns: Turn[], query: string): MessageMatch[] {
  const needle = query.trim().normalize('NFC').toLocaleLowerCase()
  if (!needle) return []
  return turns.flatMap((turn) =>
    turn.items
      .filter(
        (item) =>
          (item.type === 'userMessage' || item.type === 'agentMessage') &&
          (item.text ?? '').normalize('NFC').toLocaleLowerCase().includes(needle),
      )
      .map((item) => ({ turnId: turn.id, itemId: item.id, key: messageKey(turn.id, item.id) })),
  )
}
