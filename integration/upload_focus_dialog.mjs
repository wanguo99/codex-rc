// Appended only to the reviewed 015 helper prefix in a temporary test.
// No credentials, workspace paths, error text, fixture names or file data in the receipt.
const failures = ['conflict', 'gateway', 'malformed', 'mismatch']
const cancellations = ['cancel', 'escape', 'enter', 'backdrop', 'drag']
const focused = (el) => el.evaluate((node) => document.activeElement === node)
const inline = { name: 'kept.txt', mimeType: 'text/plain', buffer: Buffer.from('ok') }
const statusFor = { conflict: 409, gateway: 503, malformed: 201, mismatch: 201, stable: 201 }
const touch = false

async function scenario(ctx, kind) {
  const { page, versions, controls, a, publish, assetServer } = ctx
  page.setDefaultTimeout(8000)
  const changed = cancellations.includes(kind)
  const second = { ...file, name: 'next.txt' }
  const report = { kind, touch, posts: 0, wire: 0, status: 0, correctBody: false, errors: 0, cycles: 0 }
  page.on('pageerror', () => report.errors++)
  page.on('request', (req) => {
    if (req.url().includes('/project-files?')) report.posts++
  })
  // Inspect the native XHR bytes delivered over loopback to the mock asset server,
  // including WebKit. Do not reconstruct a missing Playwright interception buffer.
  await page.route('**/project-files?*', (r) => r.continue())
  assetServer.serveApi(async (route) => {
    const req = route.request()
    report.wire++
    report.correctBody = req.method() === 'POST' &&
      new URL(req.url()).pathname === path + '/project-files' &&
      new URL(req.url()).search === '?connectionEpoch=east-epoch' &&
      req.headers()['x-rc-file-name'] === file.name &&
      req.headers()['content-type'] === 'application/octet-stream' &&
      req.postDataBuffer().equals(file.buffer)
    const status = report.status = statusFor[kind] ?? 409
    if (kind === 'malformed') return route.fulfill({ status, body: 'incomplete' })
    if (status !== 201) return route.fulfill({ status, json: { detail: 'Fixture stopped' } })
    return route.fulfill({ status, json: { name: file.name, size: file.buffer.length + Number(kind === 'mismatch') } })
  })
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await ctx.sessionRow(a.title).locator('.thread-row').click()
  await controls.waitForLiveSelection('east', 'shared')
  await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await page.locator('.attachment-upload-toggle:enabled').waitFor()
  const editor = page.getByLabel('会话消息输入')
  await editor.fill(draft)
  const trigger = button(page, '添加附件')
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), trigger.press('Enter')])
  report.launchedFocused = await focused(trigger)
  const items = [inline, file]
  if (failures.includes(kind)) items.push(second)
  await picker.setFiles(items)
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(panel, '上传原文件')
  const cancel = button(panel, '取消')
  const kept = page.locator('.attached-file').getByText(inline.name, { exact: true })
  const scope = ['east', 'east-epoch', 'shared', null]
  try {
    await confirm.waitFor()
    await paint(page)
    assert.equal(await panel.getAttribute('aria-modal'), 'true')
    assert.equal(await panel.locator('li').count(), items.length - 1)
    assert.equal(await panel.getByText(inline.name).count(), 0)
    assert.equal(await panel.locator('code').innerText(), original)
    assert.ok(await confirm.isEnabled())
    assert.ok(await kept.isVisible())
    report.initialCancel = await focused(cancel)
    assert.ok(report.initialCancel)
    await panel.evaluate((node) => {
      window.uploadClicks = [0, 0]
      Array.from(node.querySelectorAll('button')).forEach((b, i) =>
        b.addEventListener('click', () => window.uploadClicks[i]++, true))
    })
    for (const [key, target] of [['Shift+Tab', confirm], ['Tab', cancel]]) {
      await page.keyboard.press(key)
      assert.ok(await focused(target))
      report.cycles++
    }
    if (kind !== 'cancel') await page.keyboard.press('Shift+Tab')
    report.hadConfirm = await focused(confirm)
    assert.equal(report.hadConfirm, kind !== 'cancel')
    await page.evaluate(holdControls, path + '/control')
    versions.west.epoch = 'first-change'
    publish()
    await page.waitForFunction(() => window.uploadControls.seen.length > 0)
    assert.deepEqual(await page.evaluate(() => window.uploadControls.seen[0]), [...scope, original])
    a.title = '同一会话目录核对'
    if (changed) a.cwd = replacement
    versions.east.revision++
    versions.west.epoch = 'second-change'
    const catalog = page.waitForResponse(async (r) => {
      if (!r.url().startsWith(ctx.origin + '/api/v2/targets/east/threads?') ||
          !r.ok() || r.request().method() !== 'GET') return false
      const result = await r.json()
      return result.epoch === versions.east.epoch && result.threads.some(
        (t) => t.id === a.id && t.cwd === a.cwd && t.title === a.title && t.activeTurnId === null)
    })
    publish()
    await catalog
    await page.locator('.chat-heading').getByText(a.title, { exact: true }).waitFor()
    await paint(page)
    report.disabled = await confirm.isDisabled()
    report.cancelFocused = await focused(cancel)
    assert.equal(report.disabled, changed)
    assert.equal(report.cancelFocused, changed)
    assert.ok(await focused(changed ? cancel : confirm))
    assert.equal(await panel.locator('code').innerText(), original)
    assert.equal(report.posts, 0)
    await page.evaluate(() => window.uploadControls.releaseOlder())
    if (changed) {
      await page.waitForFunction(() => window.uploadControls.seen.length > 1)
      assert.deepEqual(await page.evaluate(() => window.uploadControls.seen[1]), [...scope, replacement])
    }
    await page.evaluate(() => window.uploadControls.releaseFresh())
    await paint(page)
    report.retained = (await panel.locator('code').innerText()) === original &&
      (await confirm.isDisabled()) === changed && await focused(changed ? cancel : confirm)
    assert.ok(report.retained)
    for (const [key, target] of [['Tab', cancel], ['Shift+Tab', changed ? cancel : confirm]]) {
      await page.keyboard.press(key)
      assert.ok(await focused(target))
      report.cycles++
    }
    assert.equal(report.posts, 0)
    if (kind === 'cancel') {
      if (touch) await cancel.tap()
      else await cancel.click()
    } else if (kind === 'escape') {
      await page.keyboard.press('Escape')
    } else if (kind === 'backdrop' || kind === 'drag') {
      const frame = await panel.boundingBox()
      assert.ok(frame.x > 2 && frame.y > 2)
      const outside = () => page.mouse.move(2, 2)
      const inside = () => page.mouse.move(frame.x + frame.width / 2, frame.y + 12)
      report.drags = 0
      if (kind === 'drag') {
        for (const [start, end] of [[inside, outside], [outside, inside]]) {
          await start()
          await page.mouse.down()
          await end()
          await page.mouse.up()
          await paint(page)
          assert.ok(await panel.isVisible())
          assert.ok(await confirm.isDisabled())
          assert.equal(report.posts, 0)
          report.drags++
        }
      }
      if (touch) await page.touchscreen.tap(2, 2)
      else await page.mouse.click(2, 2)
    } else {
      await page.keyboard.press('Enter')
    }
    await panel.waitFor({ state: 'detached' })
    await paint(page)
    report.clicks = await page.evaluate(() => window.uploadClicks)
    report.restored = await focused(trigger)
    assert.deepEqual(report.clicks, [Number(kind === 'cancel' || kind === 'enter'), Number(!changed)])
    if (changed && report.launchedFocused) assert.ok(report.restored)
    if (!changed) {
      const notification = page.getByRole('status').filter({
        hasText: kind === 'stable' ? /已上传到工程目录 · offer.txt/ : /已完成 0\/2，已停止 · offer.txt/,
      })
      await notification.waitFor()
      report.stopped = failures.includes(kind)
      assert.ok(report.correctBody)
      assert.equal(report.status, statusFor[kind])
      assert.equal(await page.locator('.project-upload-progress').count(), 0)
      if (report.stopped) assert.equal(await page.getByText(/已上传到工程目录/).count(), 0)
    }
    await paint(page)
    report.draft = (await editor.inputValue()) === draft
    report.attachment = (await kept.isVisible()) && (await page.locator('.attached-file').count()) === 1
    report.writes = ctx.commandWrites.length + ctx.interactionWrites.length + ctx.windowWrites.length
    report.recovered = await trigger.isEnabled()
    assert.ok(report.draft && report.attachment && report.recovered)
    assert.equal(report.posts, Number(!changed))
    assert.equal(report.wire, report.posts)
    assert.equal(report.writes, 0)
    assert.equal(report.errors, 0)
    report.complete = true
  } finally {
    console.log('FOCUS ' + JSON.stringify(report))
    await page.evaluate(() => {
      window.uploadControls?.releaseOlder()
      window.uploadControls?.releaseFresh()
    })
  }
}

for (const kind of [...cancellations, 'stable', ...failures]) {
  test('INT.focus ' + kind, () =>
    withWorkspaceFixture((ctx) => scenario(ctx, kind), {
      deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
      ...(touch ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {}),
    }),
  )
}
