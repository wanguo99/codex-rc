import { test, assert, button } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'

for (const cause of ['mobile list', 'uncertain', 'turn replaced']) {
  test('a stale stop prompt closes without a mutation after ' + cause, () =>
    workbench(
      async ({ page: p, open, a, versions, publish, commandWrites }) => {
        p.setDefaultTimeout(16000)
        await open()
        await p.locator('.composer-stop:enabled').click()
        const box = p.getByRole('dialog', { name: '停止当前任务？' })
        await box.waitFor()
        if (cause === 'mobile list') {
          // A delayed mobile navigation has already been requested before the confirmation appears.
          await p.locator('.chat-header .back').evaluate((el) => el.click())
        } else {
          if (cause === 'uncertain') a.pendingUncertain = true
          else a.activeTurnId = 'new-task'
          versions.east.revision++
          versions.east.catalogRevision = (versions.east.catalogRevision ?? 0) + 1
          publish()
        }
        // CHECK delivery-stop-auto
        await gone(box)
        assert.equal(commandWrites.length, 0)
      },
      cause === 'mobile list' ? phone : {},
      ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'original' }),
    ),
  )
}

test('unknown result lookup failure keeps the original ID and no second POST', () =>
  workbench(async ({ page: p, input, open, controls, commandWrites }) => {
    await open()
    controls.loseNext = true
    await input.fill('核对失败')
    await p.locator('button.send:enabled').click()
    const buttonUnknown = button(p, '发送结果待核对')
    await buttonUnknown.waitFor()
    const id = commandWrites[0].body.operationId
    const lookup = '**/targets/east/operations/' + id
    await p.route(lookup, (r) => r.fulfill({ status: 409, json: { detail: '读取示例回执失败' } }))
    await Promise.all([p.waitForResponse(lookup), buttonUnknown.click()])
    // CHECK delivery-lookup-error
    await p.locator('.composer [role=alert]').waitFor()
    assert.equal(commandWrites.length, 1)
    assert.equal(await buttonUnknown.count(), 1)
    assert.equal(await button(p, '重新发送').count(), 0)
  }))
