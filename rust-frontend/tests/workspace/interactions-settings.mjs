import assert from 'node:assert/strict'

export async function runInteractionsSettings(context) {
  const {
    updateAttention,
    page,
    reads,
    versions,
    publish,
    interactionWrites,
    b,
    a,
    windowWrites,
    sessionRow,
    status,
    settingsWrites,
    controls,
  } = context
  // A’s editor stays focused while the independently indexed B request arrives.
  updateAttention(false)
  const banner = page.getByRole('region', { name: '待处理交互', exact: true })
  await banner.waitFor({ state: 'detached' })
  const activeEditor = page.getByLabel('会话消息输入')
  await activeEditor.fill('跨会话草稿')
  await activeEditor.focus()
  updateAttention(true, 'cross-session-request')
  const accept = banner.getByRole('button', { name: '同意本次', exact: true })
  const nextResponse = () => page.waitForResponse((response) => response.url().endsWith('/responses'))
  await accept.waitFor()
  assert.equal(await activeEditor.evaluate((node) => node === document.activeElement), true)
  assert.equal(
    await banner.locator('.request-card').count(),
    0,
    'Collapsed banners must not mount approval forms',
  )
  const detailReads = () => reads.filter((path) => path.endsWith('/interactions')).length
  const beforeBurst = detailReads()
  // Simulate unrelated transcript revisions while the same request remains pending.
  for (let i = 0; i < 12; i++) {
    versions.west.revision++
    publish()
    await page.waitForTimeout(100)
  }
  await page.waitForTimeout(350)
  assert.ok(detailReads() - beforeBurst <= 2, 'Revision burst must not repeatedly reload the same approval')
  await banner
    .locator('.interaction-banner-copy')
    .getByText(/项目 B/)
    .waitFor()
  const firstResponse = nextResponse()
  await accept.click()
  await banner.waitFor({ state: 'detached' })
  await firstResponse
  assert.equal(interactionWrites.length, 1)
  assert.equal(interactionWrites[0].id, b.id)
  assert.equal(await activeEditor.inputValue(), '跨会话草稿')
  updateAttention(true, 'terminal-first-request')
  await accept.waitFor()
  const terminalFirstButton = await accept.elementHandle()
  // Upstream resolves before the old visible option is clicked. No write may follow.
  updateAttention(false, 'terminal-first-request', false)
  await terminalFirstButton.evaluate((node) => node.click())
  await banner.waitFor({ state: 'detached' })
  assert.equal(interactionWrites.length, 1)
  assert.equal(await activeEditor.inputValue(), '跨会话草稿')
  {
    updateAttention(true, 'reused-request')
    await accept.waitFor()
    const oldButton = await accept.elementHandle()
    versions.west.epoch = 'west-next-epoch'
    updateAttention(true, 'reused-request')
    await oldButton.waitForElementState('hidden')
    await oldButton.evaluate((node) => node.click())
    assert.equal(interactionWrites.length, 1)
    await accept.waitFor()
    const response = nextResponse()
    await accept.click()
    await banner.waitFor({ state: 'detached' })
    await response
    assert.equal(interactionWrites.length, 2)
    assert.equal(interactionWrites.at(-1).body.connectionEpoch, 'west-next-epoch')
    assert.equal(await activeEditor.inputValue(), '跨会话草稿')
  }
  controls.questionMode = true
  updateAttention(true, 'question-fixture')
  const viewQuestion = banner.getByRole('button', { name: '查看', exact: true })
  const continueOption = banner.getByRole('button', { name: /^继续测试/ })
  await viewQuestion.waitFor()
  assert.equal(await continueOption.count(), 0)
  await viewQuestion.click()
  const questionResponse = nextResponse()
  await continueOption.click()
  await banner.waitFor({ state: 'detached' })
  await questionResponse
  assert.deepEqual(interactionWrites.at(-1).body.answers, { q1: ['继续测试'] })
  assert.equal(await activeEditor.inputValue(), '跨会话草稿')
  const requestKey = 'shared-window-key'
  controls.windowFixtures = {
    east: [
      {
        key: requestKey,
        method: 'item/tool/requestUserInput',
        title: '东区独立问答',
        reason: '',
        submitted: false,
        options: [],
        questions: [{ id: 'shared-q', header: '说明', question: '填写东区说明', isOther: true }],
      },
    ],
    west: [
      {
        key: requestKey,
        method: 'item/commandExecution/requestApproval',
        title: '西区独立审批',
        reason: '',
        submitted: false,
        options: ['accept', 'decline'],
      },
    ],
  }
  a.needsAttention = b.needsAttention = true
  a.pendingKeys = b.pendingKeys = [requestKey]
  a.pendingCount = b.pendingCount = 1
  await activeEditor.focus()
  versions.east.revision++
  versions.west.revision++
  publish()
  const eastWindow = page.getByRole('region', { name: '东区独立问答 · 项目 A · east', exact: true })
  const westWindow = page.getByRole('region', { name: '西区独立审批 · 项目 B · west', exact: true })
  const stack = page.locator('.interaction-window-stack')
  await stack.locator('.interaction-stack-preview').waitFor()
  assert.equal(await activeEditor.evaluate((node) => node === document.activeElement), true)
  const eastPreview = stack.getByRole('button', { name: /^显示 填写东区说明/ })
  const westPreview = stack.getByRole('button', { name: /^显示 西区独立审批/ })
  if (await eastPreview.isVisible()) await eastPreview.click()
  const draft = eastWindow.getByRole('textbox', { name: '说明：其他操作或答案' })
  const openInput = stack.getByRole('button', { name: '输入', exact: true })
  await openInput.waitFor()
  assert.equal(await eastWindow.locator('.interaction-banner-title').innerText(), '项目 A · east')
  assert.equal(await eastWindow.locator('.interaction-banner-copy small').innerText(), '填写东区说明')
  assert.equal(await draft.count(), 0)
  const close = eastWindow.getByRole('button', { name: '关闭待处理交互', exact: true })
  assert.equal(await close.innerText(), '关闭')
  await openInput.click()
  await draft.waitFor({ state: 'visible' })
  await westPreview.waitFor()
  assert.equal(await westWindow.count(), 0, 'Only the front card may expose response actions')
  assert.equal(windowWrites.length, 0)
  await draft.fill('东区待处理草稿')
  assert.equal(await close.innerText(), '关闭')
  await close.click()
  await eastWindow.waitFor({ state: 'detached' })
  await sessionRow('项目 A').locator('.red-dot.big').waitFor()
  await page.getByRole('button', { name: '快捷处理 项目 A', exact: true }).click()
  await openInput.waitFor()
  assert.equal(await draft.count(), 0)
  await openInput.click()
  assert.equal(await draft.inputValue(), '东区待处理草稿')
  controls.incompletePending = true
  versions.east.revision++
  versions.west.revision++
  publish()
  await eastWindow.getByText('请求状态待核对，暂时无法提交。').waitFor()
  assert.ok(await draft.isDisabled())
  assert.equal(await draft.inputValue(), '东区待处理草稿')
  controls.incompletePending = false
  versions.east.revision++
  versions.west.revision++
  publish()
  await eastWindow.getByRole('button', { name: '提交答案', exact: true, disabled: false }).waitFor()
  await eastWindow.getByRole('button', { name: '收起交互面板', exact: true }).click()
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 690 })
    await page.waitForFunction((expectedWidth) => {
      const stack = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
      const input = document.querySelector('.composer textarea')?.getBoundingClientRect()
      const front = document
        .querySelector('.interaction-window-stack .interaction-dock')
        ?.getBoundingClientRect()
      const rear = document.querySelector('.interaction-stack-preview')?.getBoundingClientRect()
      return (
        stack &&
        input &&
        front &&
        rear &&
        stack.left >= 0 &&
        stack.right <= expectedWidth + 1 &&
        stack.bottom <= input.top + 1 &&
        rear.top < front.bottom &&
        rear.bottom > front.bottom &&
        rear.left > front.left
      )
    }, width)
  }
  await openInput.click()
  // A mobile focus gesture may resize the viewport before pointer-up reaches
  // the page. Typing must still update the answer position in that interval.
  await draft.and(eastWindow.locator(':enabled')).waitFor()
  await draft.dispatchEvent('pointerdown', { isPrimary: true, button: 0, pointerId: 4 })
  await draft.focus()
  await page.evaluate(() => {
    const viewport = window.visualViewport
    Object.defineProperties(viewport, {
      height: { value: 225, configurable: true },
      offsetTop: { value: 28, configurable: true },
    })
    viewport.dispatchEvent(new Event('resize'))
  })
  await page.waitForFunction(() => {
    const visible = window.visualViewport
    const stack = document.querySelector('.interaction-window-stack')
    const dock = stack?.getBoundingClientRect()
    const workspace = stack?.closest('.workspace')?.getBoundingClientRect()
    const editor = document.querySelector('.composer textarea')?.getBoundingClientRect()
    const field = document.activeElement
    const rect = field?.getBoundingClientRect()
    const body = field?.closest('.dialog-body')?.getBoundingClientRect()
    const submit = document
      .querySelector('.interaction-dock .question-list > button')
      ?.getBoundingClientRect()
    return (
      visible &&
      dock &&
      workspace &&
      editor &&
      rect &&
      body &&
      submit &&
      dock.top >= visible.offsetTop + 6 &&
      dock.bottom <= visible.offsetTop + visible.height - 7 &&
      getComputedStyle(stack).position === 'absolute' &&
      Math.abs(workspace.bottom - dock.bottom - 8) < 2 &&
      dock.bottom > editor.top &&
      rect.top >= body.top &&
      rect.bottom <= body.bottom &&
      submit.bottom <= body.bottom &&
      !document.querySelector('.interaction-stack-preview')
    )
  })
  assert.equal(await draft.inputValue(), '东区待处理草稿')
  assert.equal(windowWrites.length, 0)
  await page.evaluate(() => {
    const viewport = window.visualViewport
    Object.defineProperties(viewport, {
      scale: { value: 1.3, configurable: true },
      offsetLeft: { value: 24, configurable: true },
      width: { value: 250, configurable: true },
    })
    viewport.dispatchEvent(new Event('resize'))
  })
  await page.waitForFunction(() => {
    const { offsetTop, offsetLeft, height, width } = window.visualViewport
    const dock = document.querySelector('.interaction-window-stack').getBoundingClientRect()
    return (
      dock.left >= offsetLeft + 7 &&
      dock.right <= offsetLeft + width - 7 &&
      dock.top >= offsetTop + 6 &&
      dock.bottom <= offsetTop + height - 7
    )
  })
  assert.equal(await draft.inputValue(), '东区待处理草稿')
  await page.evaluate(() => {
    delete window.visualViewport.scale
    delete window.visualViewport.offsetLeft
    delete window.visualViewport.width
    delete window.visualViewport.height
    delete window.visualViewport.offsetTop
    window.visualViewport.dispatchEvent(new Event('resize'))
  })
  await eastWindow.getByRole('button', { name: '收起交互面板', exact: true }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  await westPreview.press('Enter')
  await westWindow.waitFor()
  assert.equal(await westWindow.locator('.interaction-banner-title').innerText(), '项目 B · west')
  assert.equal(await westWindow.locator('.interaction-banner-copy small').count(), 0)
  // Check focus immediately on enablement and enforce the same three-second deadline as the main UI.
  const westAccept = westWindow.getByRole('button', { name: '同意本次', exact: true, disabled: false })
  const assertWestFocus = async () =>
    assert.ok(await westAccept.evaluate((node) => node === document.activeElement))
  await Promise.all([
    westAccept.waitFor().then(assertWestFocus),
    westAccept.and(page.locator(':focus')).waitFor({ timeout: 3000 }),
  ])
  await assertWestFocus()
  assert.equal(windowWrites.length, 0, 'Moving a card forward must not submit an answer')
  const releaseApproval = Promise.withResolvers()
  await page.route(
    '**/targets/west/threads/shared/interactions/*/responses',
    async (route) => {
      await releaseApproval.promise
      await route.fallback()
    },
    { times: 1 },
  )
  const approvalResponse = nextResponse()
  void approvalResponse.catch(() => {})
  const remaining = page.locator('.interaction-window-stack .request-card')
  try {
    await westAccept.click({ timeout: 8000 })
    await westWindow.waitFor({ state: 'detached', timeout: 3000 })
    await openInput.waitFor({ timeout: 3000 })
    assert.equal(await remaining.count(), 0, 'Advancing to a question does not expand it')
    assert.equal(windowWrites.length, 0, 'Next card moves forward before the first write finishes')
    const westPending = page
      .getByRole('region', { name: '待处理交互列表' })
      .getByRole('button', { name: /^项目 B.*1 条待处理/ })
    await sessionRow('项目 B').locator('.red-dot.big').or(westPending).first().waitFor({ timeout: 3000 })
    await openInput.click({ timeout: 3000 })
    assert.equal(await remaining.getByLabel('说明：其他操作或答案').inputValue(), '东区待处理草稿')
    assert.ok(await remaining.getByRole('button', { name: '提交答案', exact: true }).isDisabled())
  } finally {
    releaseApproval.resolve()
  }
  await approvalResponse
  assert.equal(windowWrites.length, 1)
  assert.equal(windowWrites[0].target, 'west')
  assert.equal(windowWrites[0].key, requestKey)
  await remaining.getByText('东区独立问答').waitFor()
  assert.equal(await remaining.getByLabel('说明：其他操作或答案').inputValue(), '东区待处理草稿')
  const editInteractionMode = async (automatic) => {
    await page
      .getByLabel('工作台工具', { exact: true })
      .getByRole('button', { name: '系统设置', exact: true })
      .click()
    const settings = page.getByRole('dialog', { name: '系统设置', exact: true })
    await settings.getByRole('tab', { name: '交互', exact: true }).click()
    await settings.getByLabel('待处理交互', { exact: true }).selectOption(String(automatic))
    await settings.getByRole('button', { name: '保存设置', exact: true }).click()
    await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
    await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
    await settings.waitFor({ state: 'detached' })
  }
  await editInteractionMode(false)
  const inline = page.getByRole('group', { name: '待处理交互', exact: true })
  await inline.getByText('东区独立问答', { exact: true }).waitFor()
  await stack.waitFor({ state: 'detached' })
  const inlineDraft = inline.getByLabel('说明：其他操作或答案')
  assert.equal(await inlineDraft.inputValue(), '东区待处理草稿')
  const submitAnswer = inline.getByRole('button', { name: '提交答案', exact: true })
  await page.route(
    '**/targets/east/threads/shared/interactions/*/responses',
    (route) =>
      route.fulfill({
        status: 422,
        json: {
          detail: '本次测试答复未送出。',
          code: 'INVALID_REQUEST',
          phase: 'before_dispatch',
          nextAction: 'correct',
        },
      }),
    { times: 1 },
  )
  await submitAnswer.click()
  await inline.getByText('本次测试答复未送出。', { exact: true }).waitFor()
  assert.equal(windowWrites.length, 1)
  assert.equal(await inlineDraft.inputValue(), '东区待处理草稿')
  const answerResponse = nextResponse()
  await submitAnswer.click()
  await answerResponse
  await inline.getByText('东区独立问答', { exact: true }).waitFor({ state: 'detached' })
  assert.equal(await stack.count(), 0)
  assert.equal(windowWrites.length, 2, 'Only the successful retry may send the answer')
  assert.equal(windowWrites.at(-1).target, 'east')
  assert.deepEqual(windowWrites.at(-1).body.answers, { 'shared-q': ['东区待处理草稿'] })
  await editInteractionMode(true)
  controls.windowFixtures.east = []
  a.needsAttention = b.needsAttention = false
  a.pendingKeys = b.pendingKeys = []
  a.pendingCount = b.pendingCount = 0
  versions.east.revision++
  versions.west.revision++
  publish()
  await remaining.waitFor({ state: 'detached' })
  assert.equal(windowWrites.length, 2)
  controls.windowFixtures = null
  await status.getByRole('button', { name: /^模型与权限：.+/ }).click()
  const settings = page.getByRole('dialog', { name: '模型与权限设置', exact: true })
  await settings.waitFor()
  await settings.locator('select').first().selectOption('fixture-next')
  await settings.getByRole('switch', { name: 'Fast', exact: true }).click()
  assert.equal(settingsWrites.length, 0)
  await settings.getByRole('button', { name: '应用模型', exact: true }).click()
  await settings.waitFor({ state: 'detached' })
  assert.equal(settingsWrites.length, 1)
  assert.equal(settingsWrites[0].model, 'fixture-next')
  assert.equal(settingsWrites[0].effort, 'high')
  assert.equal(settingsWrites[0].serviceTier, 'fast')
  await status.getByText('fixture-next', { exact: false }).waitFor()
  await status.getByRole('button', { name: /^模型与权限：.+/ }).click()
  const permissions = settings.getByLabel('后续轮次权限模式')
  await permissions.locator('option[value="restricted-fixture"]').waitFor({ state: 'attached' })
  assert.ok(await permissions.locator('option[value="restricted-fixture"]').isDisabled())
  await permissions.selectOption('fixture-narrow')
  assert.equal(settingsWrites.length, 1)
  await settings.getByRole('button', { name: '应用权限模式', exact: true }).click()
  await settings.waitFor({ state: 'detached' })
  assert.equal(settingsWrites.length, 2)
  assert.equal(settingsWrites[1].permissions, 'fixture-narrow')
  assert.equal(await activeEditor.inputValue(), '跨会话草稿')
  {
    controls.westUnavailable = controls.omitWestPage = false
    versions.west.revision++
    publish()
    await page.locator('.thread-entry .thread-row').filter({ hasText: '项目 B' }).waitFor()
  }
}
