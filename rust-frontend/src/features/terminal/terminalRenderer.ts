import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import type { Ref } from 'vue'

/** xterm owns rendering and escape handling. Its callbacks never store terminal text. */
export function createTerminalRenderer() {
  const fit = new FitAddon()
  const term = new Terminal({
    fontSize: 14,
    scrollback: 5000,
    cursorBlink: true,
    linkHandler: null,
    theme: { background: '#101721', foreground: '#e2e9ef', cursor: '#8de4c2' },
    screenReaderMode: false,
  })

  function attach(
    element: HTMLElement,
    compact: Ref<boolean>,
    input: (text: string) => void,
    send: (data: Uint8Array) => void,
    resize: (size: { cols: number; rows: number }) => void,
    copy: () => void,
  ) {
    term.loadAddon(fit)
    term.open(element)
    term.parser.registerOscHandler(52, () => true)
    term.parser.registerOscHandler(8, () => true)
    term.attachCustomKeyEventHandler((event) => {
      if (
        compact.value ||
        !event.ctrlKey ||
        !event.shiftKey ||
        event.altKey ||
        event.metaKey ||
        event.key.toLowerCase() !== 'c'
      )
        return true
      event.preventDefault()
      if (event.type === 'keydown' && !event.repeat) copy()
      return false
    })
    term.onData(input)
    term.onBinary((data) => send(Uint8Array.from(data, (c) => c.charCodeAt(0))))
    term.onResize(resize)
  }
  return { term, fit, attach }
}
