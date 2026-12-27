import { assert, button } from './harness.mjs'
import { workbench } from './workbench.mjs'

export const instance = (n) => n.toString(16).padStart(32, 'a')
export const slot = (n, state = 'idle', date = 1700000000000) => ({
  slot: n,
  state,
  instance: instance(n),
  confirmedAt: date,
})
export const send = (ws, body) => ws.send(JSON.stringify(body))
export const ready = (ws, more = {}) =>
  send(ws, { type: 'ready', user: 'tester', host: 'host.invalid', port: 22, cwd: '/demo', ...more })
export const managed = (ws, n, slots = [slot(n)], more = {}) => {
  ready(ws, {
    persistent: true,
    slot: n,
    inspect: true,
    instances: Object.fromEntries(slots.map((s) => [s.slot, s.instance])),
    ...more,
  })
  send(ws, { type: 'inventory', slots })
}

// This endpoint is intercepted before navigation. No PTY or external host is contacted.
export const terminal = (run, options = {}, onFrame, before) => {
  const sockets = [],
    messages = [],
    binary = [],
    closed = []
  const rig = {
    sockets,
    messages,
    binary,
    closed,
    openFrames: () => messages.filter((v) => v.type === 'open'),
    text: () => Buffer.concat(binary).toString('utf8'),
    last: () => sockets.at(-1),
  }
  return workbench(
    async (ctx) => {
      const { page: p, open } = ctx
      const panel = p.locator('.ssh-terminal:visible')
      const header = button(p, 'SSH 终端')
      await open()
      await run({ ...ctx, ...rig, panel, header, p })
      assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
    },
    { terminal: true, ...options },
    async (ctx) => {
      await ctx.page.routeWebSocket('**/api/v2/terminal', (ws) => {
        sockets.push(ws)
        ws.onClose(() => closed.push(ws))
        ws.onMessage((chunk) => {
          if (typeof chunk !== 'string') {
            binary.push(chunk)
            return
          }
          const frame = JSON.parse(chunk)
          messages.push(frame)
          if (onFrame) onFrame(ws, frame, rig)
          else if (frame.type === 'open') ready(ws)
        })
      })
      await before?.(ctx, rig)
    },
  )
}
export const openReady = async ({ header, panel }) => {
  await header.click()
  await panel.getByText('tester@host.invalid:22').waitFor()
}
export const systemPaste = (locator, text) =>
  locator.evaluate((node, text) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', text)
    node.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }))
  }, text)
