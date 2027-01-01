import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { loggedIn } from './logged-in.mjs'
import {
  assertAsyncDismissal,
  assertChoiceCards,
  presentQuestions,
  assertDismissalReceipts,
  assertLastRowWithQuestions,
  assertQuestionCards,
  assertRevisedQuestionAfterDismissal,
} from './question-cards.mjs'

test('chat: mobile attachment removal stays reachable above the keyboard without scrolling', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow, commandWrites, writes } = ctx
      const pageErrors = []
      page.on('pageerror', (error) => pageErrors.push(error.name))
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').locator('.thread-row').tap()
      const input = page.getByLabel('会话消息输入')
      const preview = page.locator('.composer .attachment-preview')
      const remove = preview.getByRole('button', { name: '移除', exact: true })
      const replace = preview.getByRole('button', { name: '替换', exact: true })
      const file = page.getByRole('button', { name: '移除文件 discard.txt', exact: true })
      const png = Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
        'base64',
      )
      // Locator clicks scroll clipped buttons into view. Hit-test both before
      // touching either, then tap the actual screen coordinates.
      async function target(button) {
        const { x, y, reachable, label, height } = await button.evaluate((el) => {
          const rect = el.getBoundingClientRect()
          const x = rect.left + rect.width / 2
          const y = rect.top + rect.height / 2
          const height = window.visualViewport.height
          const reachable =
            !el.disabled &&
            rect.bottom <= height &&
            [rect.top + 2, y, rect.bottom - 2].every((py) => el.contains(document.elementFromPoint(x, py)))
          return { x, y, reachable, label: el.getAttribute('aria-label') || el.textContent, height }
        })
        assert.ok(reachable, label + ' at viewport height ' + height)
        return [x, y]
      }
      let beforeScroll = Infinity
      for (const [width, height, count] of [
        [375, 320, 1],
        [375, 402, 1],
        [375, 667, 1],
        [320, 320, 2],
      ]) {
        await page.setViewportSize({ width, height: 812 })
        const draft = count > 1 ? '多行草稿\n保留图片说明\n第三行\n第四行\n第五行' : '保留这条未发送的草稿'
        await input.fill(draft)
        const picker = page.waitForEvent('filechooser')
        await page.getByRole('button', { name: '添加附件', exact: true }).tap()
        await (
          await picker
        ).setFiles([
          ...Array.from({ length: count }, (_, i) => ({
            name: i + '.png',
            mimeType: 'image/png',
            buffer: png,
          })),
          { name: 'discard.txt', mimeType: 'text/plain', buffer: Buffer.from('discard') },
        ])
        await file.waitFor()
        assert.equal(await replace.count(), count)
        if (count > 1) {
          // Keep navigation open while the keyboard collapses the message pane.
          // Its bottom-right shortcut would otherwise cover the second image.
          beforeScroll = writes.length
          await page.locator('.transcript').evaluate(async (pane) => {
            await document.fonts.ready
            pane.dispatchEvent(new Event('wheel'))
            pane.scrollTop = pane.scrollHeight - pane.clientHeight - 140
          })
          await page.getByRole('button', { name: '跳到最新消息' }).waitFor({ timeout: 5000 })
        }
        await input.focus()
        await page.evaluate((height) => {
          Object.defineProperty(window.visualViewport, 'height', { value: height, configurable: true })
          window.visualViewport.dispatchEvent(new Event('resize'))
        }, height)
        await page.waitForFunction((h) => document.querySelector('.workspace').offsetHeight === h, height)
        await target(file)
        await target(replace.first())
        if (count > 1) {
          await target(remove.last())
          assert.equal(await page.locator('.jump-latest').isVisible(), false)
        }
        for (let n = count; n > 0; --n) {
          await page.touchscreen.tap(...(await target(remove.first())))
          await remove.nth(n - 1).waitFor({ state: 'detached', timeout: 3000 })
        }
        await page.touchscreen.tap(...(await target(file)))
        await file.waitFor({ state: 'detached', timeout: 3000 })
        assert.equal(await input.inputValue(), draft)
        await page.evaluate(() => {
          delete window.visualViewport.height
          window.visualViewport.dispatchEvent(new Event('resize'))
        })
        await page.waitForFunction(() => document.querySelector('.workspace').offsetHeight === 812)
      }
      assert.deepEqual(pageErrors, [], 'attachment layout should settle without observer errors')
      assert.deepEqual(commandWrites, [])
      // Scrolling can persist this thread's reading position after a debounce.
      // No other thread write is expected, including before the scroll.
      const reading = '/api/v2/targets/east/threads/shared/reading'
      assert.deepEqual(
        writes.filter((path, i) => path.includes('/threads/') && !(i >= beforeScroll && path === reading)),
        [],
      )
    },
    { viewport: { width: 375, height: 812 }, hasTouch: true },
  ))

test('chat: text files stay scoped and retry independently after a rejected send', async () => {
  await loggedIn(async ({ page, sessionRow, controls, commandWrites }) => {
    const open = async (name) => {
      await sessionRow(name).locator('.thread-row').click()
      await page.getByRole('heading', { name, exact: true }).waitFor()
    }
    const attach = async (files) => {
      const picker = page.waitForEvent('filechooser')
      await page.getByRole('button', { name: '添加附件', exact: true }).click()
      await (await picker).setFiles(files)
    }
    const file = { name: 'fixture.csv', content: 'item,count\nexample,7\n' }
    const listed = page.getByRole('list', { name: '待发送文件', exact: true })
    const input = page.getByLabel('会话消息输入')
    const send = page.getByRole('button', { name: '发送', exact: true })

    await open('项目 A')
    await attach([
      { name: file.name, mimeType: 'text/csv', buffer: Buffer.from(file.content) },
      { name: 'discard.txt', mimeType: 'text/plain', buffer: Buffer.from('synthetic discarded') },
      { name: 'unsupported.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7') },
    ])
    await listed.getByText(file.name, { exact: true }).waitFor()
    await page.getByText('请选择 UTF-8 文本文件。', { exact: true }).waitFor()
    await listed.getByRole('button', { name: '移除文件 discard.txt', exact: true }).click()
    assert.equal(await listed.getByRole('listitem').count(), 1)
    assert.equal(commandWrites.length, 0)

    await open('项目 B')
    await listed.waitFor({ state: 'detached' })
    await open('项目 A')
    await listed.getByText(file.name, { exact: true }).waitFor()
    await input.fill('查看合成附件')
    controls.rejectNext = true
    const rejected = page.waitForResponse(
      (response) => new URL(response.url()).pathname.endsWith('/messages') && response.status() === 409,
    )
    await send.click()
    await rejected
    await page.getByRole('button', { name: '发送失败' }).waitFor()
    assert.equal(await input.inputValue(), '')
    assert.equal(await listed.count(), 0)
    assert.deepEqual(commandWrites[0].body.files, [file])

    await page.setViewportSize({ width: 390, height: 844 })
    await page
      .locator('.interaction-window-stack')
      .getByRole('button', { name: '关闭待处理交互', exact: true })
      .click()
    await input.fill('另一条草稿')
    await page.getByRole('button', { name: '发送失败' }).click()
    await page.getByRole('button', { name: '重新发送', exact: true }).click()
    await page
      .locator('.message.user[data-message-key]')
      .getByText(/文件附件 fixture\.csv/)
      .waitFor()
    assert.equal(await input.inputValue(), '另一条草稿')
    assert.deepEqual(commandWrites[1].body.files, [file])
    await attach([{ name: file.name, mimeType: 'text/csv', buffer: Buffer.from(file.content) }])
    await listed.getByText(file.name, { exact: true }).waitFor()
    const preflight = Promise.withResolvers()
    await page.route(
      '**/targets/east/threads/shared/control',
      async (route) => {
        await preflight.promise
        await route.fallback()
      },
      { times: 1 },
    )
    try {
      await input.focus()
      assert.ok(await input.evaluate((node) => node === document.activeElement))
      // Keep Safari's button-click focus behavior even on Chromium.
      await send.evaluate((button) => button.click())
      assert.ok(await input.evaluate((node) => node !== document.activeElement))
      assert.equal(commandWrites.length, 2, 'Keyboard dismissal does not wait for the send preflight')
    } finally {
      preflight.resolve()
    }
    await listed.waitFor({ state: 'detached' })
    await page
      .locator('.message.user[data-message-key]')
      .getByText(/另一条草稿/)
      .waitFor()
    assert.equal(await page.getByText(/文件附件 fixture\.csv/).count(), 2)
    assert.equal(commandWrites.length, 3)
    assert.deepEqual(commandWrites[2].body.files, [file])
  })
})

test('interactions: separate question cards can rotate through four choices', () =>
  withWorkspaceFixture(assertChoiceCards))

test('interactions: dismissible notifications leave the last mobile session tappable', () =>
  withWorkspaceFixture(assertLastRowWithQuestions, { hasTouch: true, viewport: { width: 320, height: 680 } }))

for (const mode of ['dock', 'inline']) {
  test(`interactions: an edited asynchronous question survives an earlier close (${mode})`, () =>
    withWorkspaceFixture((ctx) => assertRevisedQuestionAfterDismissal(ctx, mode === 'inline')))
  test(`interactions: dismiss only one asynchronous question (${mode})`, () =>
    withWorkspaceFixture((ctx) => assertAsyncDismissal(ctx, mode === 'inline'), {
      hasTouch: true,
      viewport: { width: 320, height: 680 },
    }))
  for (const blocking of [false, true]) {
    test(`interactions: separate question cards (${mode}, ${blocking ? 'blocking' : 'async'})`, async () =>
      withWorkspaceFixture((ctx) => assertQuestionCards(ctx, mode, blocking), { hasTouch: true }))
  }
}

test('interactions: stale, rejected and unconfirmed asynchronous dismissals never resend an answer', () =>
  withWorkspaceFixture(assertDismissalReceipts))

async function pauseNextRead(page, path) {
  const release = Promise.withResolvers()
  await page.route(
    path,
    async (route) => {
      await release.promise
      await route.fallback()
    },
    { times: 1 },
  )
  return { started: page.waitForRequest(path), resume: release.resolve }
}

for (const outcome of [
  'ready',
  'muted',
  'muted-inline',
  'muted-late-index',
  'edited',
  'disconnected',
  'detail-unavailable',
  'dismiss',
]) {
  test(`interactions: front async answer with a same-thread approval (${outcome})`, async () => {
    await loggedIn(async (ctx) => {
      const { page, a, controls, publish, updateAttention, versions, windowWrites, sessionRow } = ctx
      const stack = page.locator('.interaction-window-stack')
      updateAttention(false)
      await stack.waitFor({ state: 'detached' })
      await sessionRow('项目 A').locator('.thread-row').click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      const bubble = page.locator('.message.user').filter({ hasText: '排队的明确答案' })
      const queued = bubble.getByRole('status', { name: '已排队，等待发送' })
      const approval = {
        key: 'ordered-approval',
        title: '同一会话的独立审批',
        method: 'item/commandExecution/requestApproval',
        reason: '',
        options: ['accept', 'decline'],
        submitted: false,
        command: 'echo fixture',
        cwd: '/fixture/project',
        contextIncomplete: false,
      }
      const question = {
        key: 'ordered-question',
        title: '同一会话的异步提问',
        method: 'agentMessage/asyncQuestion',
        reason: '',
        options: [],
        submitted: false,
        blocking: false,
        dismissVersion: 'd'.repeat(64),
        responseDisabled: true,
        questions: [{ id: 'answer', header: '说明', question: '请填写本次答复', isOther: true }],
      }
      const update = () => {
        ++versions.east.revision
        publish()
      }
      controls.windowFixtures = { east: [approval, question], west: [] }
      a.needsAttention = true
      a.pendingKeys = [approval.key, question.key]
      a.pendingCount = 2
      update()
      const questionPreview = stack.getByRole('button', { name: /^显示 请填写本次答复/ })
      const openInput = stack.getByRole('button', { name: '输入', exact: true })
      const answerBox = stack.getByRole('textbox', { name: '说明：其他操作或答案' })
      const queue = stack.getByRole('button', { name: '排队提交', exact: true })
      const cancel = stack.getByRole('button', { name: '取消排队', exact: true })
      await questionPreview.click()
      await openInput.click()
      await answerBox.fill('排队的明确答案')
      await queue.click()
      await answerBox.waitFor({ state: 'detached' })
      await queued.waitFor()
      await stack.getByRole('button', { name: '同意本次', exact: true }).waitFor()
      const dismiss = stack.getByRole('button', { name: '关闭异步提问', exact: true })
      assert.equal(await dismiss.count(), 0, 'A queued answer cannot be closed or submitted again')
      await cancel.click()
      await bubble.waitFor({ state: 'detached' })
      await questionPreview.click()
      await openInput.click()
      assert.equal(await answerBox.inputValue(), '排队的明确答案')
      if (outcome === 'dismiss') {
        await Promise.all([page.waitForResponse('**/ordered-question/responses'), dismiss.click()])
        await stack.getByRole('button', { name: '同意本次', exact: true }).waitFor()
        await stack.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
        await stack.waitFor({ state: 'detached' })
        await sessionRow('项目 A').locator('.red-dot.big').waitFor()
        assert.deepEqual(
          windowWrites.map(({ key, body }) => [key, body.dismiss]),
          [[question.key, true]],
        )
        assert.deepEqual(
          controls.windowFixtures.east.map((item) => item.key),
          [approval.key],
        )
        assert.deepEqual(ctx.commandWrites, [])
        return
      }
      await queue.click()
      await cancel.waitFor()
      await queued.waitFor()
      assert.equal(
        windowWrites.length,
        0,
        'Queueing an answer cannot execute the approval or send blocked input',
      )

      if (outcome === 'disconnected') {
        controls.setTargetConnection('east', 'offline')
        await cancel.waitFor({ state: 'detached' })
        await bubble.waitFor({ state: 'detached' })
        assert.equal(windowWrites.length, 0)
        return
      }

      if (outcome === 'detail-unavailable') {
        const detail = '**/targets/east/threads/shared/interactions'
        await page.route(detail, (route) => route.fulfill({ status: 503, json: {} }), { times: 1 })
        update()
        await stack.getByText('暂时无法作答，请重新核验。', { exact: true }).waitFor()
        await cancel.waitFor({ state: 'detached' })
        await bubble.waitFor({ state: 'detached' })
        await stack.locator('.interaction-banner-main').click()
        const retry = stack.getByRole('button', { name: '重新核验' })
        await page.route(
          detail,
          (route) =>
            route.fulfill({
              json: {
                targetId: 'east',
                epoch: versions.east.epoch,
                threadId: 'shared',
                attached: true,
                pendingUncertain: true,
                needsAttention: true,
                pending: [{ ...approval, contextVersion: 'a'.repeat(64) }],
              },
            }),
          { times: 1 },
        )
        await Promise.all([page.waitForResponse(detail), retry.click()])
        await stack.getByRole('button', { name: '重新核验', disabled: false }).waitFor()
        assert.equal(await stack.locator('.request-card').count(), 0)
        question.responseDisabled = false
        await retry.click()
        await questionPreview.waitFor()
        await questionPreview.click()
        await openInput.waitFor()
        assert.deepEqual(windowWrites, [])
        assert.deepEqual(ctx.commandWrites, [])
        return
      }

      const entry = sessionRow('项目 A')
      async function muteWhileQueued() {
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '勿扰', exact: true }).click()
        await entry.getByLabel('已勿扰').waitFor()
        await stack.waitFor({ state: 'detached' })
        await queued.waitFor()
      }
      let approve = stack.getByRole('button', { name: '同意本次', exact: true })
      if (outcome === 'muted-inline') {
        await muteWhileQueued()
        await page.getByRole('button', { name: '系统设置', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '系统设置' })
        await dialog.getByRole('tab', { name: '交互', exact: true }).click()
        await dialog.getByLabel('待处理交互', { exact: true }).selectOption({ label: '会话内' })
        await dialog.getByRole('button', { name: '保存设置' }).click()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        await dialog.getByRole('button', { name: '关闭设置', exact: true }).click()
        await entry.locator('.row-more').click()
        await entry.getByRole('button', { name: '取消勿扰', exact: true }).click()
        const inline = page.locator('.reader-inline-interaction')
        approve = inline.getByRole('button', { name: '允许本次', exact: true })
        await approve.waitFor()
        await cancel.waitFor()
        await queued.waitFor()
        assert.equal(await inline.locator('.request-card').count(), 1)
        assert.equal(await inline.getByText('请填写本次答复', { exact: true }).count(), 0)
        assert.equal(await stack.locator('.interaction-banner-main, .request-card').count(), 0)
        assert.equal(windowWrites.length, 0)
      }
      const catalog =
        outcome === 'muted-late-index' && (await pauseNextRead(page, '**/targets/east/threads?*'))
      const approved = page.waitForResponse((response) =>
        response.url().endsWith('/ordered-approval/responses'),
      )
      await approve.click()
      await approved
      await cancel.waitFor()
      await queued.waitFor()
      assert.equal(await page.locator('.message.user:not([data-message-key])').count(), 1)
      assert.deepEqual(
        windowWrites.map((write) => write.key),
        [approval.key],
      )
      if (outcome === 'muted' || catalog) {
        await muteWhileQueued()
        assert.equal(windowWrites.length, 1)
      }
      if (catalog) await catalog.started
      const pending = catalog && (await pauseNextRead(page, '**/targets/east/pending'))
      question.responseDisabled = false
      // A fresh close token cannot invalidate a still-current queued answer.
      if (outcome === 'ready') question.dismissVersion = 'e'.repeat(64)
      if (outcome === 'edited') question.questions[0].question = '请核对已修改的问题'
      const answered =
        outcome === 'edited'
          ? undefined
          : page.waitForResponse((response) => response.url().endsWith('/ordered-question/responses'))
      async function finishCatalog() {
        if (!pending) return
        // Finish the older catalog after a new revision has arrived, before
        // the new pending index. Its stale snapshot must not cancel delivery.
        await pending.started
        ctx.a2.title = '已返回较早的目录'
        catalog.resume()
        try {
          await sessionRow(ctx.a2.title).waitFor()
          assert.ok(await queued.isVisible(), 'The earlier catalog cannot cancel a queued answer')
          assert.equal(windowWrites.length, 1)
        } finally {
          pending.resume()
        }
      }
      update()
      if (answered) {
        await Promise.all([answered, finishCatalog()])
        await stack.waitFor({ state: 'detached' })
        await bubble.locator('.message-delivery').waitFor({ state: 'detached' })
        assert.equal(await bubble.count(), 1)
        assert.deepEqual(
          windowWrites.map(({ key }) => key),
          [approval.key, question.key],
        )
        assert.deepEqual(windowWrites[1].body.answers, { answer: ['排队的明确答案'] })
      } else {
        await stack.getByText('排队答案未发送，请按最新内容作答。', { exact: true }).waitFor()
        await bubble.waitFor({ state: 'detached' })
        await openInput.click()
        assert.equal(await answerBox.inputValue(), '', 'Changed questions need a fresh explicit answer')
        assert.equal(windowWrites.length, 1)
        await answerBox.fill('重新核对后的答案')
        const sent = page.waitForResponse((response) =>
          response.url().endsWith('/ordered-question/responses'),
        )
        await stack.getByRole('button', { name: '提交答案', exact: true }).click()
        await sent
        await stack.waitFor({ state: 'detached' })
        assert.deepEqual(windowWrites[1].body.answers, { answer: ['重新核对后的答案'] })
        assert.equal(windowWrites.length, 2)
      }
    })
  })
}

for (const coalesced of [false, true])
  test('INT-002/047: a new signed question follows an empty detail, delayed index ' + coalesced, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, controls, sessionRow, windowWrites, commandWrites, versions } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const dock = page.locator('.interaction-dock')
      const close = dock.getByRole('button', { name: '关闭异步提问', exact: true })
      const index = '**/targets/east/pending'
      const emptyRead = Promise.withResolvers()
      const gate = Promise.withResolvers()
      const question = (text, version) => {
        const [request] = presentQuestions(
          ctx,
          [{ id: 'fixed', question: text, isOther: true, options: [] }],
          false,
          true,
        )
        Object.assign(request, {
          responseDisabled: true,
          contextVersion: null,
          dismissVersion: version.repeat(64),
        })
      }
      question('第一版范围', 'a')
      await dock.getByText('第一版范围', { exact: true }).waitFor()
      await page.route(index, async (route) => {
        if (controls.windowFixtures.east.length) return route.fallback()
        const revision = versions.east.revision
        emptyRead.resolve()
        await gate.promise
        await route.fulfill({
          json: { targetId: 'east', epoch: versions.east.epoch, revision, complete: true, items: [] },
        })
      })
      const emptyDetail = page.waitForResponse(
        async (r) => r.url().endsWith('/shared/interactions') && (await r.json()).pending.length === 0,
      )
      try {
        await close.click()
        await Promise.all([emptyDetail, emptyRead.promise])
        await dock.waitFor({ state: 'detached' })
        assert.equal(windowWrites.length, 1)
        if (!coalesced) {
          gate.resolve()
          await sessionRow('项目 A').locator('.red-dot.big').waitFor({ state: 'detached' })
        }
        question('第二版范围', 'b')
      } finally {
        gate.resolve()
      }
      await dock.getByText('第二版范围', { exact: true }).waitFor()
      assert.equal(await dock.getByText('第一版范围', { exact: true }).count(), 0)
      assert.equal(windowWrites.length, 1)
      await Promise.all([
        page.waitForResponse('**/east/threads/shared/interactions/card-fixed/responses'),
        close.click(),
      ])
      await dock.waitFor({ state: 'detached' })
      assert.deepEqual(
        windowWrites.map(({ body }) => [body.dismiss, body.contextVersion]),
        [
          [true, 'a'.repeat(64)],
          [true, 'b'.repeat(64)],
        ],
      )
      assert.deepEqual(commandWrites, [])
    }),
  )
