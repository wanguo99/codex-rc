import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'

// Hold only this component's next paint, after the real Blob read has settled.
test('W16-073 a pending attachment frame belongs to its selection, permission and lifetime', async (t) => {
  const page = await component(t)
  await page.evaluate(async () => {
    const { useAttachments } = await import('/src/features/composer/useAttachments.ts')
    const selected = Vue.shallowRef({ target: 'host', epoch: '1', threadId: 'alpha' })
    const canSend = Vue.ref(true)
    const archived = Vue.ref(false)
    const applied = []
    let editor
    const app = Vue.createApp({
      setup() {
        editor = useAttachments(
          {
            hiddenInput: () => false,
            attachments: () => [],
            fileAttachments: () => [],
            updateAttachments: (scope) => applied.push(scope.threadId),
          },
          {},
          selected,
          archived,
          { canSend, busy: Vue.ref(false), checking: Vue.ref(false) },
          Vue.ref(false),
          (scope) => scope === selected.value,
          () => undefined,
        )
        return () => Vue.h('div')
      },
    })
    app.mount('#app')
    const frames = new Map(),
      listeners = new Set()
    let seq = 0
    const add = document.addEventListener.bind(document),
      remove = document.removeEventListener.bind(document)
    document.addEventListener = (type, fn, ...args) => {
      if (type === 'visibilitychange') listeners.add(fn)
      return add(type, fn, ...args)
    }
    document.removeEventListener = (type, fn, ...args) => {
      if (type === 'visibilitychange') listeners.delete(fn)
      return remove(type, fn, ...args)
    }
    window.requestAnimationFrame = (fn) => {
      frames.set(++seq, fn)
      return seq
    }
    window.cancelAnimationFrame = (id) => frames.delete(id)
    window.attachmentTest = {
      start() {
        editor.pasteFiles([new File([new Uint8Array([255])], 'bad.txt', { type: 'text/plain' })])
      },
      inspect() {
        return {
          frames: frames.size,
          listeners: listeners.size,
          applied,
          reading: editor.attachmentReading.value,
          error: editor.fileError.value,
        }
      },
      switch() {
        selected.value = { ...selected.value, threadId: 'beta' }
      },
      revoke() {
        canSend.value = false
        for (const fn of [...frames.values()]) fn(performance.now())
      },
      hide() {
        canSend.value = true
        document.dispatchEvent(new Event('visibilitychange'))
      },
      resume() {
        canSend.value = true
      },
      unmount() {
        app.unmount()
      },
    }
  })
  const invoke = (method) => page.evaluate((name) => window.attachmentTest[name](), method)
  const empty = { frames: 0, listeners: 0, applied: [], reading: false, error: '' }
  for (const action of ['switch', 'revoke', 'hide', 'unmount']) {
    await invoke('resume')
    await invoke('start')
    await page.waitForFunction(() => window.attachmentTest.inspect().listeners === 1, undefined, {
      polling: 20,
      timeout: 4000,
    })
    assert.deepEqual(await invoke('inspect'), { ...empty, frames: 1, listeners: 1, reading: true })
    await invoke(action)
    const released = await invoke('inspect')
    if (action === 'hide') {
      assert.deepEqual(released, { ...empty, applied: ['beta'], error: '请选择 UTF-8 文本文件。' })
      empty.applied.push('beta')
    } else assert.deepEqual(released, empty)
  }
})
