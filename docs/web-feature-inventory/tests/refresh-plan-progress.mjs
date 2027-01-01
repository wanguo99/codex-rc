// Exercise TaskProgress and its real children in the isolated Vue fixture.
export async function progress(page, options = {}) {
  await page.evaluate(async (options) => {
    const { ApiError } = await import('/src/api.ts')
    const thread = {
      id: 'fixture',
      title: '合成任务',
      attached: true,
      canSend: true,
      collaborationMode: 'default',
      modeRevision: 'c'.repeat(32),
      flags: [],
      goalRevision: 2,
      proposalRevision: 'a'.repeat(64),
      status: 'idle',
      ...options.thread,
    }
    const goal = {
      status: 'active',
      revision: 'b'.repeat(64),
      updatedAt: 31,
      objective: '待核对的目标',
      tokensUsed: 0,
      tokenBudget: 100,
      timeUsedSeconds: 0,
      ...options.goal,
    }
    const sample = (window.sample = {
      info: {
        hasGoals: true,
        goal: options.empty ? null : goal,
        attachmentSupported: true,
        creationModes: true,
        proposal: { text: '方案草稿', revision: thread.proposalRevision, truncated: false },
        ...options.data,
      },
      control: {
        settingsPermitted: true,
        thread: { ...thread, ...options.preflight },
        operations: [],
      },
      reads: [],
      controls: 0,
      backs: 0,
      changes: [],
      reviews: [],
      state: options.state ?? 'confirmed',
      delay: options.delay,
    })
    const record = (state) => ({ id: 'demo', state, action: 'goal', goalStart: options.launch })
    await window.mount('workspace/TaskProgress.vue', {
      section: options.section ?? 'goal',
      scope: { target: 'example', epoch: 'live', threadId: 'fixture' },
      environment: '合成环境',
      thread,
      mode: options.noMode ? undefined : { enabled: true, changing: false, toggle() {} },
      current: () => true,
      writable: () => true,
      back: () => sample.backs++,
      'onUpdate:section': (next) => (window.props.section = next),
      adapter: {
        async readSessionDetails(_, signal, section) {
          sample.reads.push(section)
          signal.addEventListener('abort', () => (sample.aborted = true))
          if (sample.delay) {
            sample.delay = false
            await new Promise((resolve) => (window.finishRead = resolve))
          }
          if (sample.failure) throw new ApiError('模拟故障', sample.failure)
          return structuredClone(sample.info)
        },
        async readCommandControl() {
          sample.controls++
          if (sample.gate) await new Promise((resolve) => (window.finishControl = resolve))
          return structuredClone(sample.control)
        },
        async readCommand(_, id) {
          sample.reviews.push(id)
          return record(sample.state)
        },
      },
      async changeGoal(_, body, id) {
        sample.changes.push(body)
        id('demo')
        if (sample.state === 'confirmed')
          sample.info.goal = { ...goal, objective: body.objective, updatedAt: 32 }
        else if (sample.changed) sample.info.goal = sample.changed
        return record(sample.state)
      },
      reviewGoal() {},
    })
  }, options)
}
export const sample = (p) =>
  p.evaluate(() => {
    const { reads, controls, changes, reviews, backs, aborted } = window.sample
    return { reads, controls, changes, reviews, backs, aborted }
  })
export const adjust = (p, patch) => p.evaluate((patch) => Object.assign(window.props.thread, patch), patch)
