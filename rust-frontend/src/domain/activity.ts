import type { Item } from './session'

/** An empty frame is still a live frame. Only leaving this turn clears the overlay. */
export function recentActivity(previous: Item[], snapshot?: Item[]) {
  if (!snapshot) return []
  const combined = new Map([...previous, ...snapshot].map((item) => [item.id, item]))
  return [...combined.values()].slice(-30)
}

function preview(live?: string, saved?: string) {
  return saved && saved.startsWith(live ?? '') ? saved : live
}

export function overlayActivity(page: Item[], recent: Item[]) {
  const merged = new Map(page.map((item) => [item.id, item]))
  for (const item of recent) {
    const stored = merged.get(item.id)
    // The page can carry a longer preview than the bounded live frame.
    const text = preview(item.text, stored?.text)
    const output = preview(item.output, stored?.output)
    merged.set(item.id, {
      ...stored,
      ...item,
      text,
      output,
      truncatedText:
        text !== item.text ? stored?.truncatedText : (item.truncatedText ?? stored?.truncatedText),
      truncatedOutput:
        output !== item.output ? stored?.truncatedOutput : (item.truncatedOutput ?? stored?.truncatedOutput),
    })
  }
  return [...merged.values()]
}

export const needsOutput = (item: Item) =>
  item.truncatedOutput && item.status !== 'inProgress' && item.status !== 'pending'
