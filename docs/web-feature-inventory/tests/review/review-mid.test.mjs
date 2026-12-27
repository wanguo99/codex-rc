import { assert, button, component, emitted, focused, mount, patch, test } from '../harness.mjs'
import { tick } from '../workbench.mjs'

const request = {
  key: 'scope',
  submitted: false,
  method: 'item/permissions/requestApproval',
  title: '权限申请',
  options: ['accept', 'decline'],
  contextVersion: 'a'.repeat(64),
}

test('权限申请只在文件系统读取列表中声明宽范围时，紧凑条和展开标题都提升风险提示', async (t) => {
  const p = await component(t)
  const permission = (read) => ({ ...request, permissions: { fileSystem: { read } } })
  await mount(
    p,
    'InteractionPanel.vue',
    {
      dock: true,
      title: '演示',
      quickRequest: permission(['/fixture/scoped']),
    },
    ['quickAnswer'],
  )
  const badge = p.locator('.interaction-tone-label')
  assert.equal(await badge.innerText(), '权限')
  for (const path of ['/', '~/**', '/etc/sample', '/home/example/**', ' /usr/ ']) {
    await patch(p, { quickRequest: permission(['/fixture/scoped', path]) })
    // CHECK review-mid-wide-read
    assert.equal(await badge.innerText(), '高风险')
    await patch(p, { quickRequest: permission(['/fixture/scoped']) })
    assert.equal(await badge.innerText(), '权限')
  }
  await patch(p, { quickRequest: permission(['/']) })
  await p.locator('.interaction-banner-main').press('Enter')
  // CHECK review-mid-wide-read-detail
  assert.equal(await p.locator('h2 .interaction-tone-label').innerText(), '高风险')
  assert.deepEqual(await emitted(p), [])
})

test('短摘要分别在有差异、网络上下文和额外权限时提示查看详情', async (t) => {
  const p = await component(t)
  const preview = p.locator('.request-preview')
  const base = { ...request, method: 'item/fileChange/requestApproval', fileChanges: '样例文件' }
  await mount(p, 'PendingCard.vue', { request: base, sourceEnvironment: '示例', disabled: false })
  assert.equal(await preview.innerText(), '文件：样例文件')
  await patch(p, { request: { ...base, diff: '+ 新行' } })
  // CHECK review-mid-summary-diff
  assert.equal(await preview.innerText(), '文件：样例文件… · 查看详情')
  await patch(p, {
    request: {
      ...request,
      method: 'item/commandExecution/requestApproval',
      networkContext: { host: 'example.invalid', protocol: 'https' },
    },
  })
  // CHECK review-mid-summary-network
  assert.equal(await preview.innerText(), '网络访问请求… · 查看详情')
  await patch(p, { request: { ...request, permissions: { fileSystem: { read: ['/fixture/scoped'] } } } })
  // CHECK review-mid-summary-scope
  assert.equal(await preview.innerText(), '权限申请… · 查看详情')
})

async function queuePanel(p, { blocked = true, invalid = false, signed = true }) {
  const prompt = {
    ...request,
    method: 'agentMessage/asyncQuestion',
    key: 'single',
    title: '模拟异步题',
    blocking: false,
    responseDisabled: true,
    options: [],
    ...(signed ? { dismissVersion: 'b'.repeat(64) } : {}),
    questions: [{ id: 'single', header: '输入', question: invalid ? '' : '填写答案', isOther: true }],
  }
  await p.evaluate(
    async (pending) => {
      const host = document.getElementById('app')
      host.className = 'workspace'
      host.style.cssText = 'display:block;width:100vw;height:100vh'
      const keys = pending.map((entry) => entry.key)
      const drafts = new Map(keys.map((key) => [key, Vue.reactive({ values: {}, candidates: {} })]))
      window.actionCount = { sends: 0, queues: 0 }
      await window.mount('InteractionDock.vue', {
        sources: [
          {
            scope: { target: 'east', epoch: 'one', threadId: 'example' },
            environment: '模拟设备',
            title: '测试',
            keys,
            revision: 1,
          },
        ],
        busy: false,
        read: async () => ({
          pending,
          drafts,
          needsAttention: true,
          permitted: true,
          messagePermitted: true,
          blocked: false,
          complete: true,
        }),
        automatic: () => true,
        canNotify: () => true,
        status: () => 'ready',
        responseState: () => undefined,
        respond: async () => {
          window.actionCount.sends++
          return { state: 'confirmed' }
        },
        previewQueued: () => {
          window.actionCount.queues++
          return () => {}
        },
      })
    },
    blocked ? [prompt, request] : [prompt],
  )
  await p.locator('.interaction-banner-main').click()
  const field = p.getByPlaceholder('输入其他操作或答案')
  await field.waitFor()
  return {
    field,
    submit: button(p, '提交答案'),
    queue: button(p, '排队提交'),
    close: button(p, '关闭异步提问'),
    collapse: button(p, '收起异步提问'),
    count: () => p.evaluate(() => window.actionCount),
  }
}

test('同一会话含阻塞项时仅有效单题允许排队并独立关闭，题干为空不出现队列及独立关闭', async (t) => {
  const p = await component(t)
  const valid = await queuePanel(p, {})
  // CHECK review-mid-queue-available
  assert.ok(await valid.field.isEnabled())
  assert.ok(await valid.close.isEnabled())
  assert.ok(await valid.queue.isDisabled())
  await valid.field.fill('未提交答案')
  assert.ok(await valid.queue.isEnabled())
  assert.deepEqual(await valid.count(), { sends: 0, queues: 0 })
  const invalid = await queuePanel(p, { invalid: true })
  // CHECK review-mid-dismiss-invalid
  assert.equal(await invalid.close.count(), 0)
  assert.ok(await invalid.collapse.isEnabled())
  // CHECK review-mid-queue-invalid
  assert.equal(await invalid.queue.count(), 0)
  assert.ok(await invalid.field.isDisabled())
  assert.ok(await invalid.submit.isDisabled())
  assert.deepEqual(await invalid.count(), { sends: 0, queues: 0 })
})

test('没有同组阻塞项时不可排队，缺关闭版本只允许在本页收起', async (t) => {
  const p = await component(t)
  const single = await queuePanel(p, { blocked: false })
  // CHECK review-mid-queue-alone
  assert.ok(await single.field.isDisabled())
  assert.equal(await single.queue.count(), 0)
  assert.ok(await single.submit.isDisabled())
  assert.ok(await single.close.isEnabled())
  assert.deepEqual(await single.count(), { sends: 0, queues: 0 })
  const legacy = await queuePanel(p, { blocked: false, signed: false })
  // CHECK review-mid-dismiss-legacy
  assert.equal(await legacy.close.count(), 0)
  await legacy.collapse.click()
  await p.locator('.interaction-window-stack').waitFor({ state: 'hidden' })
  assert.deepEqual(await legacy.count(), { sends: 0, queues: 0 })
})

test('从长计划切到长目标再切回时，重读对应分区、恢复各自的阅读位置并聚焦标题', async (t) => {
  const p = await component(t, { viewport: { width: 890, height: 540 } })
  await p.evaluate(async () => {
    window.reads = []
    window.resets = []
    const scroll = Element.prototype.scrollTo
    Element.prototype.scrollTo = function (...args) {
      if (this.matches('.progress-body'))
        window.resets.push([this.closest('[role="dialog"]').getAttribute('aria-label'), ...args])
      return scroll.apply(this, args)
    }
    await window.mount('workspace/TaskProgress.vue', {
      section: 'plan',
      thread: {
        id: 'example',
        title: '合成测试',
        status: 'idle',
        flags: [],
        attached: true,
        goalRevision: 1,
      },
      scope: { target: 'demo', epoch: 'one', threadId: 'example' },
      environment: '示例',
      current: () => true,
      writable: () => false,
      mode: { enabled: false, changing: false },
      'onUpdate:section': (key) => {
        window.props.section = key
      },
      adapter: {
        readSessionDetails: async (_, signal, key) => {
          window.reads.push(key)
          if (key === 'goal')
            return {
              hasGoals: true,
              goal: { status: 'paused', objective: '长目标示例\n'.repeat(90), updatedAt: 1 },
            }
          return {
            plan: {
              turnId: 'example',
              steps: Array.from({ length: 52 }, (_, i) => ({ step: '合成阶段' + i, status: 'pending' })),
            },
          }
        },
      },
    })
  })
  const body = p.locator('.progress-body')
  const action = (name) => button(p, '查看' + name)
  const heading = (name) => p.getByRole('heading', { name, exact: true })
  const scrollDown = async () => {
    const top = await body.evaluate((el) => {
      el.scrollTop = el.scrollHeight
      return el.scrollTop
    })
    assert.ok(top > 50)
  }
  const state = () =>
    p.evaluate(() => ({
      reads: window.reads,
      resets: window.resets,
      top: document.querySelector('.progress-body').scrollTop,
    }))
  await action('任务目标').waitFor()
  const planTop = (await scrollDown().then(state)).top
  await action('任务目标').click()
  await action('工作计划').waitFor()
  await tick(p)
  // CHECK review-mid-section-goal
  assert.deepEqual(await state(), { reads: ['plan', 'goal'], resets: [['任务目标', 0, 0]], top: 0 })
  assert.ok(await focused(heading('任务目标')))
  assert.equal(await body.getByText('合成阶段1', { exact: true }).count(), 0)
  await button(p, '展开完整目标').click()
  await scrollDown()
  await action('工作计划').click()
  await action('任务目标').waitFor()
  await tick(p)
  // CHECK review-mid-section-plan
  assert.deepEqual(await state(), {
    reads: ['plan', 'goal', 'plan'],
    resets: [
      ['任务目标', 0, 0],
      ['工作计划', 0, planTop],
    ],
    top: planTop,
  })
  assert.ok(await focused(heading('工作计划')))
  assert.equal(await body.getByText(/长目标示例/).count(), 0)
})
