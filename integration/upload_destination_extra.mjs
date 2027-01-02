// Used as a continuation of the pinned picker setup in upload_destination_pair.mjs.
// The original XHR has completed. Hold only its first onload callback, once.
function holdFirstReceipt() {
  const gate = window.destinationGate
  const send = XMLHttpRequest.prototype.send
  let first = true
  XMLHttpRequest.prototype.send = function (file) {
    if (first && file instanceof File) {
      first = false
      const onload = this.onload
      if (typeof onload !== 'function') throw Error('missing callback')
      this.onload = function (event) {
        let released = false
        gate.pause()
        gate.firstReady =
          this.status === 201 && this.response?.size === file.size && this.response?.name === file.name
        gate.nextFile = () => {
          if (released) return
          released = true
          gate.allowControl = true
          return onload.call(this, event)
        }
      }
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function exercise({
  page,
  activate,
  more,
  editor,
  paint,
  snapshot,
  heading,
  selected,
  epoch,
  identity,
}) {
  const note = page.getByRole('status').filter({ hasText: /已上传到工程目录|已完成 \d+\/\d+，已停止/ })
  const offer = page.getByRole('dialog', { name: '附件超限' })
  const confirm = button(offer, '上传原文件')
  const cancel = button(offer, '取消')
  const between = scenario === 'between'
  const waiting = scenario === 'waiting'
  const inspecting = scenario === 'cancel' || scenario === 'confirmed'
  const authorize = {
    url: selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch),
    device: identity.deviceId,
  }
  const replies = []
  page.on('response', (r) => {
    if (r.url() === authorize.url) replies.push(r)
  })
  const movedHeading = heading.filter({ hasText: 'moved current' })
  if (!overflow) await activate(more)
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    activate(button(page, overflow ? '添加附件' : '上传到工程目录')),
  ])
  if (overflow) {
    await picker.setFiles([{ ...files[0], mimeType: 'text/plain' }])
    await confirm.waitFor()
    assert.ok((await confirm.isEnabled()) && (await cancel.isEnabled()))
    assert.equal(await offer.locator('code').innerText(), '/workspace')
    assert.equal(await offer.locator('li').count(), 1)
    assert.ok((await offer.locator('li').innerText()).includes(files[0].name))
  }
  check(
    'INT.destination.extraPicker',
    !!authorize.device && !counts.attempts && (overflow || picker.isMultiple()),
    '原工作目录选件或超限清单，无写入',
  )
  const gate = (callback) => page.evaluate(callback)
  counts.cancelEnabled = false
  counts.confirmDisabled = false
  counts.firstStored = false
  counts.cancelNotice = false
  if (between) await gate(holdFirstReceipt)
  await page.evaluate((data) => window.destinationGate.begin(data), {
    base: selected.split('/threads/')[0],
    target: identity.target,
    thread: identity.thread,
    epoch,
    selected,
    arm: inspecting,
  })
  try {
    expected = authorize
    if (!waiting) {
      if (overflow) await activate(confirm)
      else await picker.setFiles(files)
    }
    if (inspecting) {
      await page.waitForFunction(() => window.destinationGate.stats.held === 1)
      await page.getByText('正在核对工作目录…', { exact: true }).waitFor()
      assert.equal(counts.attempts, 0)
    }
    if (between) {
      await page.waitForFunction(() => window.destinationGate.firstReady === true)
      assert.equal(counts.attempts, 1)
      assert.ok(!onScreen(await snapshot()))
      await stage('move')
      counts.firstStored = true
      assert.equal(counts.attempts, 1)
      assert.ok(!onScreen(await snapshot()))
      await gate(() => window.destinationGate.nextFile())
    } else if (scenario === 'cancel') {
      const stop = button(page.locator('.project-upload-progress'), '取消')
      counts.cancelEnabled = await stop.isEnabled()
      await activate(stop)
    } else if (waiting || scenario === 'confirmed') {
      await stage('move')
      await movedHeading.waitFor()
      await page.waitForFunction(() => window.destinationGate.stats.movedCatalog > 0)
      await paint()
      assert.equal(counts.attempts, 0)
      if (waiting) {
        assert.equal(await offer.locator('code').innerText(), '/workspace')
        counts.cancelEnabled = await cancel.isEnabled()
        counts.confirmDisabled = await confirm.isDisabled()
        await activate(cancel)
        await offer.waitFor({ state: 'detached' })
      }
    }
    if (inspecting) await gate(() => window.destinationGate.release())
    check(
      'INT.destination.extraTiming',
      !inspecting || (await snapshot()).held === 1,
      '已独立确认操作顺序，两个目录仅在规定时点变化',
    )
    if (!waiting) await note.waitFor()
    await more.waitFor()
    await paint()
    const text = (await note.isVisible()) ? await note.innerText() : ''
    counts.changedNotice = text.includes('工作目录已变化，请重新选择')
    counts.successNotice = text.includes('已上传到工程目录') && text.includes(files.at(-1).name)
    counts.cancelNotice = text.includes('已取消上传')
    counts.draft = (await editor.inputValue()) === draft
    await until(() => replies.length === counts.attempts)
    for (const [i, response] of replies.entries()) {
      counts.statuses.push(response.status())
      if (response.status() === 201) {
        const receipt = await response.json()
        if (receipt.name === files[i].name && receipt.size === files[i].buffer.length) counts.exactReceipts++
      }
    }
    counts.transport = await snapshot()
    const state = counts.transport
    check(
      'INT.destination.extraReceipt',
      state.sameScope &&
        state.held === state.released &&
        state.sentSizes.length === counts.attempts &&
        state.sentSizes.every((n, i) => n === files[i].buffer.length) &&
        counts.statuses.filter((s) => s === 201).length === counts.exactReceipts,
      '真实回包、选件字节数和界面终态',
    )
  } finally {
    if (!counts.transport) counts.transport = await snapshot()
    await gate(() => {
      window.destinationGate.nextFile?.()
      window.destinationGate.drain()
    })
  }
}

function onScreen(stats) {
  return stats.movedCatalog || stats.movedControl
}
