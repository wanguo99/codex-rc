  // 017. Inserted in the 010 run() after its login, scope and original-directory checks.
  const tag = original.projectDirectoryVersion
  const valid = (v) => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v)
  assert.equal(valid(tag), !old)
  const direct = async () => {
    await activate(more)
    const [handle] = await Promise.all([
      page.waitForEvent('filechooser'),
      activate(button(page, '上传到工程目录')),
    ])
    assert.ok(handle.isMultiple())
    return handle
  }
  const choose = async () => {
    const [handle] = await Promise.all([page.waitForEvent('filechooser'), activate(button(page, '添加附件'))])
    return handle
  }
  const small = { name: 'inline.txt', mimeType: 'text/plain', buffer: Buffer.from('kept') }
  const preview = page.locator('.attached-file').getByText('inline.txt', { exact: true })
  const panel = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(panel, '上传原文件')
  const cancel = button(panel, '取消')
  const focused = (locator) => locator.evaluate((node) => node === document.activeElement)
  const url = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  const replies = []
  page.on('response', (reply) => {
    if (reply.url() === url) replies.push(reply)
  })
  const arm =
    ['late', 'visible', 'reselect', 'hold', 'holdSame', 'mobileMove', 'holdVisible', 'stop'].includes(
      scenario,
    ) ||
    (batch && scenario !== 'between')
  const intro = { target, base, thread, epoch, selected, arm, index: Number(batch), version: tag }
  const note = page.getByRole('status').filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止/ })
  const moved = async () => {
    await heading.filter({ hasText: 'moved current' }).waitFor()
    await page.waitForFunction(() => window.destinationGate.stats.movedCatalog > 0)
    await paint()
  }
  let stamp = tag
  const authorize = () => {
    expected = { url, device: identity.deviceId, version: stamp }
  }
  const directPicker = old || overflow ? null : await direct()
  check('INT.destination.picker', !!identity.deviceId && !counts.attempts, '选件前没有工程写入')
  try {
    if (old) {
      await (
        await choose()
      ).setFiles([small, { name: 'large.txt', mimeType: 'text/plain', buffer: Buffer.alloc(1048577, 65) }])
      await preview.waitFor()
      await paint()
      check(
        'INT.destination.old',
        !(await more.count()) && !(await panel.count()) && !counts.attempts,
        '旧控制快照禁用工程上传，保留普通附件',
      )
    } else {
      if (mobile) {
        assert.ok(narrow)
        await activate(button(page, '返回会话列表'))
        await row.waitFor()
        await editor.waitFor({ state: 'hidden' })
        await page.setViewportSize({ width: 1360, height: 840 })
        await editor.waitFor()
        assert.equal(await editor.inputValue(), draft)
      }
      if (overflow) {
        if (scenario === 'paste') {
          await editor.focus()
          await editor.evaluate((input) => {
            const data = new DataTransfer()
            data.items.add(new File(['kept'], 'inline.txt', { type: 'text/plain' }))
            data.items.add(new File([new Uint8Array(1048577).fill(65)], 'large.txt', { type: 'text/plain' }))
            const evt = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
            Object.defineProperty(evt, 'clipboardData', { value: data })
            input.dispatchEvent(evt)
          })
        } else {
          const choices = [{ ...files[0], mimeType: 'text/plain' }]
          if (scenario === 'cancel') choices.unshift(small)
          await (await choose()).setFiles(choices)
        }
        await confirm.waitFor()
        counts.cancelFocused = await focused(cancel)
        counts.originalShown = (await panel.locator('code').innerText()) === '/workspace'
        check(
          'INT.focus.picker',
          counts.cancelFocused &&
            counts.originalShown &&
            (await confirm.isEnabled()) &&
            (await cancel.isEnabled()) &&
            (await panel.locator('li').count()) === 1 &&
            (await panel.locator('li').innerText()).includes(files[0].name) &&
            !counts.attempts,
          '超限转存仍展示选件目录，取消先获焦',
        )
        await page.keyboard.press('Shift+Tab')
        counts.confirmFocused = await focused(confirm)
        assert.ok(counts.confirmFocused)
      }
      await page.evaluate((data) => window.destinationGate.begin(data), intro)
      if (scenario === 'between') await page.evaluate(holdFirstReceipt)
      if (scenario === 'lost') {
        // Forward one real H101 once. Drop delivery after verifying the service response.
        await page.route(
          url,
          async (route) => {
            const req = route.request()
            assert.ok(permit(req))
            writes.push(req.url())
            const result = await route.fetch({ maxRetries: 0, maxRedirects: 0 })
            assert.equal(result.status(), 201)
            replies.push({ request: () => req, status: () => result.status(), json: () => result.json() })
            await route.abort('connectionreset')
          },
          { times: 1 },
        )
      }
      if (transit) {
        counts.forwarded = 0
        await page.route(url, async (route) => {
          if (counts.forwarded || route.request().method() !== 'POST') return route.abort()
          try {
            await page.evaluate(() => window.destinationGate.pause())
            if (scenario !== 'transitSame') await stage('move')
            const state = await snapshot()
            assert.ok(
              state.sameScope &&
                !state.movedCatalog &&
                !state.movedControl &&
                !counts.attempts &&
                !state.held &&
                state.sequence[0] === 'old' &&
                state.sequence.at(-1) === 'post' &&
                state.sentSizes.length === 1,
            )
            counts.forwarded++
            authorize()
            return route.fallback()
          } catch {
            return route.abort()
          }
        })
      }
      if (!transit && (!arm || batch)) authorize()
      if (scenario === 'cancel') {
        await stage('move')
        await moved()
        await panel.getByRole('alert').waitFor()
        check(
          'INT.focus.expired',
          (await confirm.isDisabled()) &&
            (await focused(cancel)) &&
            (await panel.locator('code').innerText()) === '/workspace',
          '失效确认不能上传，焦点转至取消',
        )
        await activate(cancel)
        await panel.waitFor({ state: 'detached' })
      } else {
        if (scenario === 'returned') {
          await stage('move')
          await moved()
          await stage('back')
          await heading.filter({ hasText: 'returned current' }).waitFor()
          await more.waitFor()
          await paint()
        }
        if (overflow) {
          if (mobile) {
            await page.setViewportSize({ width: 390, height: 844 })
            await editor.waitFor({ state: 'hidden' })
            await row.waitFor()
            await activate(confirm)
          } else await page.keyboard.press('Enter')
          await panel.waitFor({ state: 'detached' })
        } else await directPicker.setFiles(files)
        if (scenario === 'between') {
          await page.waitForFunction(() => window.destinationGate.firstReady === true)
          await stage('move')
          const pending = await snapshot()
          check(
            'INT.destination.first',
            counts.attempts === 1 && !pending.movedControl && !pending.movedCatalog,
            '第一份 201 待交付，已核对原目录实物，页面未收到变化',
          )
          await page.evaluate(() => window.destinationGate.nextFile())
        }
        if (arm) {
          await page.waitForFunction(() => window.destinationGate.stats.held === 1)
          let fresh
          if (scenario === 'reselect')
            fresh = page.waitForResponse(
              async (r) =>
                r.url() === selected + '/control' &&
                r.ok() &&
                (await r.json()).thread.cwd === '/workspace/example',
            )
          if (scenario === 'stop') {
            const stop = button(page.locator('.project-upload-progress'), '取消')
            assert.ok(await stop.isEnabled())
            await activate(stop)
          } else if (scenario !== 'holdSame') await stage('move')
          if (!late) await moved()
          const before = await snapshot()
          counts.visibleBefore = await heading.filter({ hasText: 'moved current' }).isVisible()
          counts.catalogBefore = before.movedCatalog
          counts.controlsBefore = before.movedControl
          check(
            'INT.destination.before',
            before.sameScope &&
              before.held === 1 &&
              !before.released &&
              before.heldVersion &&
              before.sentSizes.length === Number(batch) &&
              counts.attempts === Number(batch) &&
              (late
                ? !counts.visibleBefore && !counts.catalogBefore && !counts.controlsBefore
                : counts.visibleBefore && counts.catalogBefore > 0),
            '扣住本次逐件复核，核对选件版本和目录变化的可见性',
          )
          authorize()
          await page.evaluate(() => window.destinationGate.release())
          if (fresh) {
            await note.waitFor()
            const data = await (await fresh).json()
            check(
              'INT.destination.rejected',
              !counts.attempts &&
                (await note.innerText()).includes('重新选择') &&
                valid(data.projectDirectoryVersion) &&
                data.projectDirectoryVersion !== tag &&
                data.targetId === target &&
                data.thread.id === thread &&
                data.epoch === epoch,
              '原选择失效，本人重新选择前未写入',
            )
            stamp = data.projectDirectoryVersion
            authorize()
            await (await direct()).setFiles(files)
          }
        }
        if (mobile) {
          await page
            .getByRole('status', { includeHidden: true })
            .filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止/ })
            .waitFor({ state: 'attached' })
          counts.atList = (await row.isVisible()) && !(await editor.isVisible())
          check('INT.destination.mobile', counts.atList, '列表上方确认后留在列表')
          await page.setViewportSize({ width: 1360, height: 840 })
          await editor.waitFor()
        }
        await note.waitFor()
        await more.waitFor()
        await paint()
        const text = await note.innerText()
        counts.changedNotice = text.includes('重新选择') && text.includes('目录')
        counts.successNotice = text.includes('已上传到工程目录') && text.includes(files.at(-1).name)
        counts.mismatch = text.includes('回执不匹配')
        const stopped = scenario === 'stop'
        const lost = scenario === 'lost'
        if (stopped) counts.cancelled = text.includes('已取消上传')
        if (lost) counts.unconfirmed = text.includes('上传连接异常，请核对目标目录后重试')
        const ok = stable || ['holdSame', 'transitSame', 'paste', 'reselect', 'mobile'].includes(scenario)
        const reject = ['late', 'transit', 'hold', 'overflowTransit', 'afterFirst', 'mobileMove'].includes(
          scenario,
        )
        const statuses = ok
          ? files.map(() => 201)
          : batch
            ? reject
              ? [201, 409]
              : [201]
            : reject
              ? [409]
              : invalid || lost
                ? [201]
                : []
        await until(() => replies.length === counts.attempts)
        for (const [i, reply] of replies.entries()) {
          const headers = (await reply.request().headersArray()).filter(
            (x) => x.name.toLowerCase() === 'x-rc-project-directory-version',
          )
          assert.equal(headers.length, 1)
          assert.ok(headers[0].value === stamp)
          counts.statuses.push(reply.status())
          const body = await reply.json()
          if (reply.status() === 201) {
            assert.ok(
              body.name === files[i].name &&
                body.size === files[i].buffer.length &&
                body.projectDirectoryVersion === stamp,
            )
            counts.exactReceipts++
          } else {
            assert.equal(body.code, 'PROJECT_DIRECTORY_CHANGED')
            counts.rejection = body.code
          }
        }
        const end = await snapshot()
        counts.transport = end
        check(
          'INT.destination.receipt',
          end.sameScope &&
            end.held === end.released &&
            (scenario === 'between'
              ? !end.movedCatalog && end.movedControl > 0
              : !late || (!end.movedCatalog && !end.movedControl)) &&
            (!transit || counts.forwarded === 1) &&
            end.sentSizes.length === counts.attempts &&
            end.sentSizes.every((n, i) => n === files[i].buffer.length) &&
            counts.statuses.length === counts.attempts &&
            JSON.stringify(statuses) === JSON.stringify(counts.statuses) &&
            statuses.filter((s) => s === 201).length === counts.exactReceipts &&
            counts.successNotice === ok &&
            (ok ||
              (text.includes('已完成 ' + Number(batch) + '/' + files.length) &&
                text.includes(files[Number(batch)].name) &&
                (stopped
                  ? counts.cancelled
                  : lost
                    ? counts.unconfirmed
                    : invalid
                      ? counts.mismatch && end.tampered
                      : counts.changedNotice))),
          '逐件核验原版本请求头、实际回执、停队位置和页面结果',
        )
      }
    }
    counts.draft = (await editor.inputValue()) === draft
    if (old || ['paste', 'cancel'].includes(scenario)) {
      await preview.waitFor()
      counts.inline = true
    }
    check('INT.destination.draft', counts.draft && (counts.inline || !old), '保留消息草稿和有效附件')
  } finally {
    if (!counts.transport) counts.transport = await snapshot()
    await page.evaluate(() => window.destinationGate.drain())
  }
  await paint()
