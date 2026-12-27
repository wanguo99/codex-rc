export async function copyText(text: string, current?: () => boolean): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // Do not let a delayed rejection overwrite a more recent copy.
    if (current && !current()) return false
    // Older browsers or untrusted development certificates may block the Clipboard API.
    const focused = document.activeElement as HTMLElement | null
    const selection = document.getSelection()
    const ranges = selection
      ? Array.from({ length: selection.rangeCount }, (_, i) => selection.getRangeAt(i).cloneRange())
      : []
    const input = document.createElement('textarea')
    input.value = text
    input.readOnly = true
    input.style.position = 'fixed'
    input.style.opacity = '0'
    input.style.pointerEvents = 'none'
    document.body.appendChild(input)
    try {
      input.focus({ preventScroll: true })
      input.select()
      input.setSelectionRange(0, text.length)
      return document.execCommand('copy')
    } catch {
      return false
    } finally {
      input.remove()
      focused?.focus({ preventScroll: true })
      if (selection) {
        selection.removeAllRanges()
        for (const range of ranges) selection.addRange(range)
      }
    }
  }
}
