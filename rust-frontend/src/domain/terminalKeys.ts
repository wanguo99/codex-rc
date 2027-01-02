/** Terminal control sequences are shared by the system and on-screen keyboards. */
export const keys: Record<string, string> = {
  'Ctrl+C': '\x03',
  Esc: '\x1b',
  Tab: '\t',
  Home: '\x1b[H',
  End: '\x1b[F',
  退格: '\x7f',
  '←': '\x1b[D',
  '↑': '\x1b[A',
  '↓': '\x1b[B',
  '→': '\x1b[C',
}
export const editKeys: Record<string, string> = {
  deleteContentBackward: '\x7f',
  deleteContentForward: '\x1b[3~',
  insertLineBreak: '\r',
  insertParagraph: '\r',
}
export const nativeKeys: Record<string, string> = {
  Enter: '\r',
  Backspace: '\x7f',
  Escape: keys.Esc,
  Tab: keys.Tab,
  ArrowUp: keys['↑'],
  ArrowDown: keys['↓'],
  ArrowLeft: keys['←'],
  ArrowRight: keys['→'],
}
export const needsReview = (text: string) => /[\r\n\u2028\u2029]|[\x00-\x08\x0b-\x1f\x7f]/.test(text)
