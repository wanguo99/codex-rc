import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const west = { targetId: 'west', threadId: 'shared', epoch: 'west-epoch' }
const first = 'a'.repeat(64)
const second = 'b'.repeat(64)
const button = (locator, name) => locator.getByRole('button', { name, exact: true })
const readPath = '**/targets/west/threads/shared/interactions'
const writePath = readPath + '/*/responses'
const approval = {
  key: 'same-request',
  method: 'item/fileChange/requestApproval',
  title: '合成审批',
  reason: '合成变更',
  fileChanges: 'fixture.txt',
  diff: '+新增内容',
  contextVersion: first,
  submitted: false,
  options: ['accept', 'decline'],
}

async function session(run, initial = approval) {
  await withWorkspaceFixture(async (ctx) => {
    const { page } = ctx
    page.setDefaultTimeout(7000)
    const data = { item: { ...initial }, writes: [] }
    await page.route(readPath, (route) =>
      route.fulfill({
        json: {
          ...west,
          attached: true,
          needsAttention: !!data.item,
          pendingUncertain: false,
          pending: data.item ? [data.item] : [],
        },
      }),
    )
    await page.route(writePath, (route) => {
      const body = route.request().postDataJSON()
      data.writes.push(body)
      ctx.updateAttention(false)
      return route.fulfill({
        json: {
          ...west,
          operationId: body.operationId,
          action: 'interaction',
          state: 'confirmed',
          reviewed: false,
        },
      })
    })
    await loginWorkspace(ctx)
    await page.locator('.interaction-banner-main').waitFor()
    await run({ ...ctx, data })
  })
}

test('missing version and unsupported requests cannot be answered', async () => {
  await session(
    async ({ page, data }) => {
      assert.equal(await button(page, '同意本次').isEnabled(), false)
      assert.equal(await button(page, '拒绝').isEnabled(), false)
      await page.locator('.interaction-submit-status').getByText(/刷新/).waitFor()
      await page.locator('.interaction-banner-main').click()
      assert.equal(await page.locator('.request-card button.option:enabled').count(), 0)
      assert.equal(data.writes.length, 0)
    },
    { ...approval, contextVersion: null },
  )
  await session(
    async ({ page, data }) => {
      await page.locator('.interaction-banner-main').click()
      assert.equal(await page.locator('.request-card button.option:enabled').count(), 0)
      assert.equal(data.writes.length, 0)
    },
    { ...approval, method: 'unknown/request' },
  )
})

test('same key and visible content with a new version stops the first click, then binds the new choice', async () => {
  await session(async ({ page, data }) => {
    data.item.contextVersion = second
    const accept = button(page, '同意本次')
    await accept.click()
    await page
      .locator('.interaction-submit-status')
      .getByText(/本次操作未发送/)
      .waitFor()
    assert.equal(data.writes.length, 0)
    // The refusal can render while the replacement context is still being checked.
    await accept.and(page.locator(':enabled')).waitFor()
    await Promise.all([
      page.waitForResponse(writePath),
      accept.evaluate((el) => {
        el.click()
        el.click()
      }),
    ])
    await page.waitForFunction(() => !document.querySelector('.interaction-banner-main'))
    assert.equal(data.writes.length, 1)
    assert.equal(data.writes[0].contextVersion, second)
    assert.equal(data.writes[0].choice, 'accept')
    assert.equal(data.writes[0].connectionEpoch, west.epoch)
  })
})

test('an unavailable response remains blocked until the exact receipt proves rejection', async () => {
  await session(async ({ page, data }) => {
    const read = '**/targets/west/operations/*'
    await page.route(
      writePath,
      (route) => {
        data.writes.push(route.request().postDataJSON())
        return route.fulfill({ status: 404, json: { detail: '暂时不可用' } })
      },
      { times: 1 },
    )
    await page.route(read, (route) => {
      const id = new URL(route.request().url()).pathname.split('/').at(-1)
      assert.equal(id, data.writes[0].operationId)
      assert.equal(route.request().method(), 'GET')
      return route.fulfill({
        json: { ...west, action: 'interaction', operationId: id, state: 'rejected', reviewed: false },
      })
    })
    const accept = button(page, '同意本次')
    const result = page.waitForResponse(read)
    await accept.click()
    const status = page.locator('.interaction-submit-status')
    await status.getByText(/待核对/).waitFor()
    assert.equal(await accept.isEnabled(), false)
    await result
    await status.getByText(/未执行/).waitFor()
    assert.equal(data.writes.length, 1)
    await Promise.all([page.waitForResponse(writePath), button(page, '拒绝').click()])
    assert.equal(data.writes.length, 2)
    assert.equal(data.writes[1].choice, 'decline')
    assert.notEqual(data.writes[0].operationId, data.writes[1].operationId)
  })
})

test('an incomplete empty index keeps the last prompt disabled until verified', async () => {
  await session(async ({ page, versions, publish, data }) => {
    const path = '**/targets/west/pending'
    await page.route(path, (route) =>
      route.fulfill({
        json: {
          targetId: 'west',
          epoch: west.epoch,
          revision: versions.west.revision,
          complete: false,
          items: [],
        },
      }),
    )
    const accept = button(page, '同意本次')
    const received = page.waitForResponse(path)
    versions.west.revision++
    publish()
    await received
    await page.locator('.interaction-banner-main').waitFor()
    await page.waitForFunction(() =>
      [...document.querySelectorAll('button')].some(
        (item) => item.textContent.trim() === '同意本次' && item.disabled,
      ),
    )
    assert.equal(await accept.isEnabled(), false)
    assert.equal(data.writes.length, 0)
    await page.unroute(path)
    versions.west.revision++
    publish()
    await Promise.all([page.waitForResponse(writePath), accept.click()])
    assert.equal(data.writes.length, 1)
  })
})

for (const version of ['same', 'changed', 'missing']) {
  test('queued answers require a stable signed question · ' + version, async () => {
    await withWorkspaceFixture(async (ctx) => {
      const { page, controls, versions, publish, windowWrites } = ctx
      page.setDefaultTimeout(8500)
      const question = {
        key: 'waiting-question',
        method: 'agentMessage/asyncQuestion',
        title: '异步提问',
        reason: '',
        options: [],
        submitted: false,
        blocking: false,
        responseDisabled: true,
        contextVersion: version === 'missing' ? null : first,
        questions: [{ id: 'q', header: '说明', question: '请填写等待中的答复', isOther: true }],
      }
      controls.windowFixtures = { east: [], west: [approval, question] }
      await loginWorkspace(ctx)
      const stack = page.locator('.interaction-window-stack')
      await stack.getByRole('button', { name: /^显示 请填写等待中的答复/ }).click()
      const open = button(stack, '输入')
      const field = stack.getByLabel('说明：其他操作或答案')
      const queue = button(stack, '排队提交')
      await open.click()
      if (version === 'missing') {
        await stack.getByText('当前会话暂不接受答案，请先处理阻塞交互或等待恢复。', { exact: true }).waitFor()
        assert.equal(await queue.count(), 0)
        assert.equal(await field.isEnabled(), false)
        assert.equal(windowWrites.length, 0)
        return
      }
      await field.fill('用户明确选择的排队内容')
      await queue.click()
      await button(stack, '取消排队').waitFor()
      assert.equal(windowWrites.length, 0)
      const reply =
        version === 'same' ? page.waitForResponse('**/interactions/waiting-question/responses') : undefined
      await Promise.all([
        page.waitForResponse('**/interactions/same-request/responses'),
        button(stack, '拒绝').click(),
      ])
      question.responseDisabled = false
      if (version === 'changed') question.contextVersion = second
      versions.west.revision++
      publish()
      if (version === 'changed') {
        await stack.getByText('排队答案未发送，请按最新内容作答。', { exact: true }).waitFor()
        await open.click()
        assert.equal(await field.inputValue(), '')
        assert.equal(await button(stack, '提交答案').isEnabled(), false)
        await button(stack, '找回之前的答案').click()
        assert.equal(await field.inputValue(), '用户明确选择的排队内容')
        assert.equal(windowWrites.length, 1)
        await Promise.all([
          page.waitForResponse('**/interactions/waiting-question/responses'),
          button(stack, '提交答案').click(),
        ])
      }
      await reply
      await stack.waitFor({ state: 'detached' })
      assert.deepEqual(
        windowWrites.map((w) => w.key),
        [approval.key, question.key],
      )
      assert.equal(windowWrites[1].body.contextVersion, question.contextVersion)
      assert.deepEqual(windowWrites[1].body.answers, { q: ['用户明确选择的排队内容'] })
    })
  })
}

test('a new signed question clears the old selection and only sends the reviewed answer', async () => {
  const question = {
    key: approval.key,
    method: 'item/tool/requestUserInput',
    title: '合成问答',
    reason: '',
    submitted: false,
    options: [],
    contextVersion: first,
    questions: [{ id: 'q1', header: '说明', question: '填写旧答案', isOther: true }],
  }
  await session(async ({ page, data }) => {
    await page.locator('.interaction-banner-main').click()
    const answer = page.getByLabel('说明：其他操作或答案')
    await answer.fill('旧答案')
    data.item = {
      ...question,
      contextVersion: second,
      questions: [{ ...question.questions[0], question: '重新填写' }],
    }
    await button(page, '提交答案').click()
    await page
      .locator('.interaction-submit-status')
      .getByText(/本次操作未发送/)
      .waitFor()
    assert.equal(data.writes.length, 0)
    await page.locator('.interaction-banner-main').click()
    await page.getByText('重新填写', { exact: true }).waitFor()
    assert.equal(await answer.inputValue(), '')
    assert.equal(await button(page, '提交答案').isEnabled(), false)
    await answer.fill('新答案')
    await Promise.all([page.waitForResponse(writePath), button(page, '提交答案').click()])
    assert.equal(data.writes.length, 1)
    assert.equal(data.writes[0].contextVersion, second)
    assert.deepEqual(data.writes[0].answers, { q1: ['新答案'] })
  }, question)
})

test('an inline answer uses the observed version and a before-dispatch rejection updates the same card', async () => {
  await session(async ({ page, data, sessionRow }) => {
    await sessionRow('项目 B').click()
    await button(page.getByLabel('工作台工具', { exact: true }), '系统设置').click()
    const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
    await settings.getByRole('tab', { name: '交互', exact: true }).click()
    const preference = settings.getByRole('combobox', { name: '待处理交互', exact: true })
    assert.deepEqual(
      await preference.evaluate((el) => Array.from(el.options, (o) => [o.value, o.text, o.selected])),
      [
        ['true', '全局前置（默认）', true],
        ['false', '会话内', false],
      ],
    )
    await preference.selectOption('false')
    await button(settings, '保存设置').click()
    await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
    await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
    const inline = page.getByRole('group', { name: '待处理交互', exact: true })
    await inline.getByText('合成审批', { exact: true }).waitFor()
    assert.equal(data.writes.length, 0)
    await page.reload()
    await sessionRow('项目 B').click()
    await inline.getByText('合成审批', { exact: true }).waitFor()
    assert.equal(data.writes.length, 0)
    await page.route(
      writePath,
      (route) => {
        data.writes.push(route.request().postDataJSON())
        data.item = { ...approval, contextVersion: second, fileChanges: '更新后的文件' }
        return route.fulfill({
          status: 409,
          json: {
            code: 'INTERACTION_CHANGED',
            phase: 'before_dispatch',
            nextAction: 'correct',
            detail: '请重新选择。',
          },
        })
      },
      { times: 1 },
    )
    await inline.locator('.option').filter({ hasText: '拒绝' }).click()
    await inline.getByText(/更新后的文件/).waitFor()
    assert.equal(await inline.getByRole('alert').count(), 0)
    assert.equal(data.writes.length, 1)
    assert.equal(data.writes[0].contextVersion, first)
    assert.equal(await inline.locator('.option.chosen').count(), 0)
    await Promise.all([
      page.waitForResponse(writePath),
      inline.locator('.option').filter({ hasText: '拒绝' }).click(),
    ])
    assert.equal(data.writes.length, 2)
    assert.equal(data.writes[1].contextVersion, second)
    assert.equal(data.writes[1].choice, 'decline')
  })
})

test('approval: restoring a verified context does not report a content edit', async () => {
  await session(async ({ page, data, versions, publish }) => {
    const accept = button(page, '同意本次')
    const refresh = async (item) => {
      data.item = item
      const read = page.waitForResponse(readPath)
      versions.west.revision++
      publish()
      await read
    }
    await refresh({ ...approval, contextVersion: null })
    await page
      .locator('.interaction-submit-status')
      .getByText(/缺少有效/)
      .waitFor()
    assert.equal(await accept.isEnabled(), false)
    await page.locator('.thread-row').first().focus()
    await refresh({ ...approval, contextVersion: second })
    await page.waitForFunction(() =>
      Array.from(document.querySelectorAll('button')).some(
        (el) => el.textContent.trim() === '同意本次' && !el.disabled,
      ),
    )
    assert.ok(await accept.evaluate((node) => node === document.activeElement))
    assert.equal(await page.getByText(/请求内容已更新/).count(), 0)
    await button(page, '查看详情').click()
    await page.getByText('+新增内容', { exact: true }).waitFor()
    await refresh({ ...approval, diff: '+修改后的内容', contextVersion: 'c'.repeat(64) })
    await page.getByText('+修改后的内容', { exact: true }).waitFor()
    assert.equal(await page.getByText(/请求内容已更新/).count(), 0)
    assert.equal(data.writes.length, 0)
  })
})

test('question: a new turn requires review without claiming the question was edited', async () => {
  const question = {
    key: approval.key,
    method: 'agentMessage/asyncQuestion',
    title: '合成提问',
    reason: '',
    submitted: false,
    options: [],
    blocking: false,
    contextVersion: first,
    questions: [{ id: 'q', header: '说明', question: '填写说明', isOther: true }],
  }
  await session(async ({ page, data, versions, publish }) => {
    await button(page, '输入').click()
    const field = page.getByLabel('说明：其他操作或答案')
    await field.fill('未提交的内容')
    data.item = { ...question, contextVersion: second }
    versions.west.revision++
    publish()
    const recover = button(page, '找回之前的答案')
    await recover.waitFor()
    assert.equal(await page.getByText(/请求内容已更新/).count(), 0)
    assert.equal(await field.inputValue(), '')
    await recover.click()
    assert.equal(await field.inputValue(), '未提交的内容')
    assert.equal(data.writes.length, 0)
  }, question)
})
