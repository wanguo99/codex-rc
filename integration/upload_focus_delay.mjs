// Runs only as part of the synthetic, same-owner, single-session 015 fixture.
// Keep the original browser XHR. Stop either a successful H086 response before
// delivery or the H101 request before the ordinary permit check and network.
  assert.ok(current && !narrow)
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), activate(button(page, '添加附件'))])
  const authorized = {
    url: selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch),
    device: identity.deviceId,
  }
  const replies = []
  page.on('response', (r) => {
    if (r.url() === authorized.url) replies.push(r)
  })
  await picker.setFiles([{ ...files[0], mimeType: 'text/plain' }])
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(panel, '上传原文件')
  const cancel = button(panel, '取消')
  await confirm.waitFor()
  const focused = (locator) => locator.evaluate((node) => document.activeElement === node)
  counts.cancelFocused = await focused(cancel)
  counts.originalShown = (await panel.locator('code').innerText()) === '/workspace'
  counts.forwarded = 0
  check(
    'INT.focus.picker',
    counts.originalShown && counts.cancelFocused && (await cancel.isEnabled()) &&
      (await confirm.isEnabled()) && (await panel.locator('li').count()) === 1 &&
      (await panel.locator('li').innerText()).includes(files[0].name) && !counts.attempts,
    '同会话超限原件和原目录，取消获得焦点，尚未提交',
  )
  await page.keyboard.press('Shift+Tab')
  counts.confirmFocused = await focused(confirm)
  assert.ok(counts.confirmFocused)
  const transit = scenario.startsWith('transit')
  await page.evaluate((data) => window.destinationGate.begin(data), {
    target, base, thread, epoch, selected, arm: !transit,
  })
  const before = async () => {
    const prior = await snapshot()
    counts.visibleBefore = await heading.filter({ hasText: 'moved current' }).isVisible()
    counts.catalogBefore = prior.movedCatalog
    counts.controlsBefore = prior.movedControl
    check(
      'INT.focus.before',
      !counts.attempts && !counts.visibleBefore && !counts.catalogBefore && !counts.controlsBefore &&
        prior.sameScope && prior.held === Number(!transit) && !prior.released &&
        prior.sequence[0] === 'old' && prior.sequence.at(-1) === (transit ? 'post' : 'old') &&
        prior.sentSizes.length === Number(transit),
      '已核对目录及时序，尚未向服务发送原件',
    )
    expected = authorized
  }
  if (transit) {
    await page.route(authorized.url, async (route) => {
      if (counts.forwarded || route.request().method() !== 'POST') return route.abort()
      try {
        await page.evaluate(() => window.destinationGate.pause())
        if (!stable) await stage('move')
        await before()
      } catch {
        return route.abort()
      }
      counts.forwarded++
      return route.fallback()
    })
  }
  try {
    await page.keyboard.press('Enter')
    await panel.waitFor({ state: 'detached' })
    if (!transit) {
      await page.waitForFunction(() => window.destinationGate.stats.held === 1)
      if (!stable) await stage('move')
      await before()
      await page.evaluate(() => window.destinationGate.release())
    }
