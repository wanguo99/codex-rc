import assert from 'node:assert/strict'
import test from 'node:test'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { button, draft, prepare } from '../tasks/review/workspace.mjs'

test('FE13.5 W19-237/238/240/241/257/258/260–265/267/268 attachment, create only, edit, resume, pause, clear and start once', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, commandWrites, commandRecords } = ctx
      const { path, input, scope, writes } = await prepare(ctx)
      const patches = []
      let goal = null
      await page.route(path + 'details?*', (route) => {
        const req = route.request()
        assert.equal(req.method(), 'GET')
        assert.equal(new URL(req.url()).searchParams.get('section'), 'goal')
        return route.fulfill({
          json: { ...scope, thread: a, goal: { goal, attachmentSupported: true, creationModes: true } },
        })
      })
      await page.route(path + 'goal', (route) => {
        const req = route.request()
        assert.equal(req.method(), 'PATCH')
        const body = req.postDataJSON()
        assert.equal(body.connectionEpoch, scope.epoch)
        assert.ok(body.operationId)
        assert.equal(body.expectedUpdatedAt, goal?.updatedAt)
        assert.equal(body.expectedRevision, goal?.revision)
        patches.push(body)
        const start = body.creationMode === 'start'
        const active = start || body.change === 'resume'
        goal =
          body.change === 'clear'
            ? null
            : {
                objective: body.objective ?? goal?.objective,
                status: active ? 'active' : 'paused',
                attachment: body.useAttachment ? 'file' : null,
                revision: String(patches.length).repeat(64),
                updatedAt: patches.length,
              }
        const receipt = {
          ...scope,
          operationId: body.operationId,
          action: 'goal',
          state: 'confirmed',
          updatedAt: patches.length,
          reviewed: false,
          ...(start ? { goalStart: 'observed' } : {}),
        }
        commandRecords.push(receipt)
        return route.fulfill({ json: receipt })
      })
      await button(commonSessionActions(await openSessionMenu(page)), '任务目标').click()
      const sheet = page.getByRole('dialog', { name: '任务目标', exact: true })
      const action = (name) => button(sheet, name)
      const editor = sheet.getByLabel('目标内容', { exact: true })
      const submitTwice = async (name) =>
        action(name).evaluate((el) => {
          el.click()
          el.click()
        })
      await action('创建目标').click()
      const full = '查'.repeat(29999) + '🔎'
      await editor.fill(full + '余')
      await sheet.getByText('30001 / 30000', { exact: true }).waitFor()
      assert.ok(await action('创建并开始').isDisabled())
      assert.ok(await action('仅创建目标').isDisabled())
      assert.equal(await editor.inputValue(), full + '余')
      await editor.fill(full)
      await sheet.getByText('30000 / 30000', { exact: true }).waitFor()
      await sheet.getByText(/全文将保存到目标设备的 Codex 附件目录/).waitFor()
      await sheet.locator('form').evaluate((form) => form.requestSubmit())
      assert.equal(patches.length, 0)
      assert.ok(await action('仅创建目标').isEnabled())
      await submitTwice('仅创建目标')
      await sheet.getByText('预期结果 · 附件全文', { exact: true }).waitFor()
      await sheet.getByText('已暂停', { exact: true }).waitFor()
      assert.equal(patches.length, 1)
      assert.equal(patches[0].creationMode, 'paused')
      assert.equal(patches[0].objective, full)
      assert.equal(patches[0].useAttachment, true)
      await action('编辑目标').click()
      assert.equal(await editor.inputValue(), full)
      await editor.fill('只保留核对结果')
      await action('确认编辑目标').click()
      await sheet.getByText('只保留核对结果', { exact: true }).waitFor()
      assert.ok(!('useAttachment' in patches[1]))
      for (const [name, state] of [
        ['恢复目标', '已激活'],
        ['暂停目标', '已暂停'],
      ]) {
        const count = patches.length
        await action(name).click()
        assert.equal(patches.length, count)
        await action('确认' + name).click()
        await sheet.getByText(state, { exact: true }).waitFor()
        assert.equal(patches.length, count + 1)
      }
      await action('清除目标').click()
      await action('取消').click()
      assert.equal(patches.length, 4)
      await action('清除目标').click()
      await action('确认清除目标').click()
      await action('创建目标').click()
      await editor.fill('仅按明确选择开工一次')
      await submitTwice('创建并开始')
      await sheet.getByText(/已收到新一轮启动事件/).waitFor()
      assert.equal(patches.at(-1).creationMode, 'start')
      assert.deepEqual(
        patches.map((p) => p.change),
        ['create', 'edit', 'resume', 'pause', 'clear', 'create'],
      )
      assert.equal(new Set(patches.map((p) => p.operationId)).size, patches.length)
      assert.deepEqual(writes, Array(6).fill(['PATCH', '/api/v2/targets/east/threads/shared/goal']))
      assert.deepEqual(commandWrites, [])
      await action('关闭任务目标').click()
      assert.equal(await input.inputValue(), draft)
    },
    { viewport: { width: 390, height: 844 }, hasTouch: true },
  ))
