// Exercise only ordinary user actions. No forced click or programmatic submission.
async function attemptTransfer({ offer, confirm, cancel, activate, page, gate, paint }) {
  const state = () => gate(() => window.destinationGate.stats.transfer)
  if ((await state()).deferred) {
    await page.waitForFunction(() => window.destinationGate.stats.transfer.held > 0)
    await paint()
  }
  assert.equal(await offer.locator('code').innerText(), '/workspace')
  await confirm.evaluate((button) => {
    button.addEventListener(
      'click',
      () => {
        const result = window.destinationGate.stats.transfer
        result.clicks++
        result.realClick = !button.disabled
      },
      true,
    )
  })
  await cancel.evaluate((button) => {
    button.addEventListener('click', () => window.destinationGate.stats.transfer.cancels++, true)
  })
  counts.cancelEnabled = await cancel.isEnabled()
  counts.confirmDisabled = await confirm.isDisabled()
  assert.ok(counts.cancelEnabled)
  if (!counts.confirmDisabled) {
    try {
      await activate(confirm)
    } catch (err) {
      if (err.name !== 'TimeoutError' || (await state()).clicks || !(await confirm.isDisabled())) throw err
      await gate(() => {
        window.destinationGate.stats.transfer.becameDisabled = true
      })
    }
  }
  if (!(await state()).clicks) {
    assert.ok(await confirm.isDisabled())
    await activate(cancel)
  }
  await offer.waitFor({ state: 'detached' })
  const measured = await state()
  assert.equal(measured.clicks + measured.cancels, 1)
  await gate(() => window.destinationGate.releaseTransfer())
}
