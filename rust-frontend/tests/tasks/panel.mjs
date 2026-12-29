import { component } from '../fixtures/component.mjs'

// Every read is explicitly settled in the test. Completing an aborted call is
// intentional, to exercise adapters that have already started parsing a result.
export async function panel(t, options = {}) {
  const page = await component(t, options.viewport)
  await page.evaluate(async ({ section = 'plan', preview = false, attached = true }) => {
    const { createApp, h, reactive, nextTick } = window.Vue
    const { default: TaskProgress } = await import('/src/features/tasks/TaskProgress.vue')
    const reads = []
    const writes = []
    let current = true
    function pending(section, signal, child, cursor) {
      return new Promise((resolve, reject) => reads.push({ section, signal, child, cursor, resolve, reject }))
    }
    const props = reactive({
      preview,
      section,
      thread: { id: 'thread', title: '合成会话', attached, status: 'idle', flags: [] },
      scope: { target: 'scope', epoch: 'first', threadId: 'thread' },
      environment: '合成测试',
      mode: { enabled: true, changing: false, toggle: () => writes.push('mode') },
      current: () => current,
      writable: () => current,
      changeGoal: () => writes.push('goal'),
      reviewGoal: () => writes.push('review'),
      startPlan: () => writes.push('start'),
      requestPlan: () => writes.push('plan'),
      adapter: {
        recovery: (await import('/src/adapters/http/recovery.ts')).recoveryPort,
        readSessionDetails: (_, signal, section) => pending(section, signal),
        readChildTranscript: (_, child, cursor, signal) => pending('transcript', signal, child, cursor),
      },
      stageSort: {
        value: 'reverse',
        change(value) {
          props.stageSort.value = value
        },
      },
      'onUpdate:section': (section) => {
        props.section = section
      },
    })
    const app = createApp({ render: () => h(TaskProgress, { ...props }) })
    app.provide(
      (await import('/src/ports/planTools.ts')).planToolsKey,
      (await import('/src/adapters/v2/planTools.ts')).planToolsPort,
    )
    window.task = {
      app,
      props,
      writes,
      reads,
      revoke: () => {
        current = false
      },
      async update(changes) {
        Object.assign(props.thread, changes)
        await nextTick()
      },
      async resolve(index, result) {
        reads[index].resolve({ children: [], goal: null, ...result })
        await Promise.resolve()
        await nextTick()
      },
      async reject(index, message) {
        reads[index].reject(new Error(message))
        await Promise.resolve()
        await nextTick()
      },
    }
    app.mount('#app')
  }, options)
  return page
}
