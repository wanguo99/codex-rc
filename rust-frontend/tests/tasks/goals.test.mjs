import assert from 'node:assert/strict'
import { test } from 'node:test'
import { panel } from './panel.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
const editor = (page) => page.getByRole('textbox', { name: '目标内容' })
const text = '一条隔离目标'
async function manual(t, initial = {}) {
  const page = await panel(t, { section: 'goal' })
  await page.evaluate(async (initial) => {
    const { update, resolve, props, writes } = task
    await update({ collaborationMode: 'default', modeRevision: 'm1', goalRevision: 0, canSend: true })
    props.adapter.readCommandControl = () =>
      new Promise((done) => {
        const thread = JSON.parse(JSON.stringify(props.thread))
        task.control = (patch = {}, operations = []) =>
          done({
            operations,
            settingsPermitted: true,
            thread: { ...thread, ...patch },
          })
      })
    props.reviewGoal = () => {}
    props.changeGoal = async (_, body, onId) => {
      writes.push(body)
      onId('goal-op')
      return { id: 'goal-op', action: 'goal', state: 'unknown' }
    }
    await resolve(0, { hasGoals: true, attachmentSupported: true, creationModes: true, ...initial })
  }, initial)
  if (!initial.goal) {
    await button(page, '创建目标').click()
    await editor(page).fill(text)
  }
  return page
}

test('W19-596/597/617/700 accepted quiet read removes the prior denial only after returning to foreground', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.clock.install()
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000))
  await page.evaluate(async () => {
    await task.resolve(0, { hasGoals: true, goal: { objective: '旧目标', tokensUsed: 31, updatedAt: 1 } })
    task.visible = (visible) => {
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        value: visible ? 'visible' : 'hidden',
      })
      document.dispatchEvent(new Event('visibilitychange'))
    }
    window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
  })
  await page.clock.runFor(500)
  await page.evaluate(async () => {
    task.visible(false)
    await task.reject(1, '原目标不可用')
  })
  assert.equal(await page.getByRole('alert').innerText(), '原目标不可用')
  assert.equal(await page.getByText('旧目标', { exact: true }).count(), 0)
  await page.clock.runFor(2000)
  assert.equal(await page.evaluate(() => task.reads.length), 2)
  await page.evaluate(() => task.visible(true))
  await page.clock.runFor(499)
  assert.equal(await page.evaluate(() => task.reads.length), 2)
  await page.clock.runFor(1)
  assert.equal(await page.getByRole('alert').count(), 1)
  await page.evaluate(() =>
    task.resolve(2, { hasGoals: true, goal: { objective: '新目标', tokensUsed: 57, updatedAt: 2 } }),
  )
  assert.equal(await page.locator('.progress-body dd').first().innerText(), '57')
  assert.ok(await page.getByText('新目标', { exact: true }).isVisible())
  assert.equal(await page.getByRole('alert').count(), 0)
  assert.deepEqual(await page.evaluate(() => [task.reads.map((r) => r.section), task.writes]), [
    ['goal', 'goal', 'goal'],
    [],
  ])
})

test('W19-251/255/258 latest activity blocks launch while an older preflight still reports idle', async (t) => {
  const page = await manual(t)
  await button(page, '创建并开始').click()
  await page.evaluate(async () => {
    await task.update({ status: 'active', activeTurnId: 'other-turn' })
    task.control()
  })
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  assert.equal(await editor(page).inputValue(), text)
  assert.match(await page.getByRole('alert').innerText(), /会话状态已变化/)
})

test('W19-224/251/257 a target goal change during paused creation cannot be overwritten', async (t) => {
  const page = await manual(t)
  await button(page, '仅创建目标').click()
  await page.evaluate(async () => {
    await task.update({ goalRevision: 2 })
    task.control({ goalRevision: 2 })
  })
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  assert.equal(await editor(page).inputValue(), text)
  assert.ok(await page.getByRole('alert').isVisible())
})

test('W19-251/258 preflight detects a newer goal even before the event reaches the panel', async (t) => {
  const page = await manual(t)
  await button(page, '创建并开始').click()
  await page.evaluate(() => task.control({ goalRevision: 2 }))
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  assert.equal(await editor(page).inputValue(), text)
  assert.ok(await page.getByRole('alert').isVisible())
})

test('W19-251/254 losing write access while waiting leaves the draft available without sending', async (t) => {
  const page = await manual(t)
  await button(page, '仅创建目标').click()
  await page.evaluate(async () => {
    task.props.writable = () => false
    await window.Vue.nextTick()
    task.control()
  })
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  assert.equal(await editor(page).inputValue(), text)
  assert.match(await page.getByRole('alert').innerText(), /目标暂不可修改/)
})

test('W19-255 mode revision must still be the one acknowledged at launch', async (t) => {
  const page = await manual(t)
  await button(page, '创建并开始').click()
  await page.evaluate(async () => {
    await task.update({ modeRevision: 'm2' })
    task.control({ modeRevision: 'm2' })
  })
  assert.deepEqual(await page.evaluate(() => task.writes), [])
  assert.equal(await editor(page).inputValue(), text)
  assert.ok(await page.getByRole('alert').isVisible())
})

test('W19-252/294/295/296/297/298 outstanding goal checks the original receipt and refuses another action', async (t) => {
  const page = await manual(t)
  await button(page, '仅创建目标').click()
  await page.evaluate(() => {
    task.checks = []
    task.props.adapter.readCommand = async (_, id) => {
      task.checks.push(id)
      return { id, action: 'settings', state: 'confirmed' }
    }
    task.control({}, [{ action: 'goal', id: 'other-goal', state: 'unknown' }])
  })
  await button(page, '核对结果').click()
  assert.match(await page.getByRole('alert').innerText(), /操作记录范围不匹配/)
  assert.ok(await button(page, '核对结果').isEnabled())
  assert.deepEqual(await page.evaluate(() => [task.checks, task.writes]), [['other-goal'], []])
})

test('W19-240/241/257/268 pause-only requires an explicit choice and repeated click sends just one command', async (t) => {
  const page = await manual(t)
  await page.locator('.progress-body form').evaluate((form) => form.requestSubmit())
  assert.equal(await page.evaluate(() => typeof task.control), 'undefined')
  await page.evaluate(() => {
    const button = document.querySelector('.goal-choices button.outline')
    button.click()
    button.click()
    task.control()
  })
  await button(page, '核对结果').waitFor()
  assert.deepEqual(await page.evaluate(() => task.writes), [
    { change: 'create', objective: text, creationMode: 'paused' },
  ])
})

test('W19-240/241/258/265/268 start explicitly sends one validated long objective, without an extra message', async (t) => {
  const page = await manual(t)
  await editor(page).fill('测'.repeat(4001))
  await button(page, '创建并开始').click()
  await page.evaluate(() => task.control())
  await button(page, '核对结果').waitFor()
  assert.deepEqual(
    await page.evaluate(() =>
      task.writes.map(({ objective, ...rest }) => ({ ...rest, length: objective.length })),
    ),
    [{ change: 'create', creationMode: 'start', useAttachment: true, length: 4001 }],
  )
})

test('W19-700 a later quiet read must not clear an identical goal submission error', async (t) => {
  const page = await panel(t, { section: 'goal' })
  await page.clock.install()
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000))
  const refresh = async (index) => {
    await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
    await page.clock.runFor(500)
    await page.evaluate((index) => task.resolve(index, { hasGoals: true, creationModes: true }), index)
  }
  await page.evaluate(async () => {
    await task.update({ collaborationMode: 'default', modeRevision: 'first' })
    await task.reject(0, '无法完成操作')
    task.props.adapter.readCommandControl = async () => {
      throw new Error('无法完成操作')
    }
  })
  const error = page.getByRole('alert')
  assert.equal(await error.innerText(), '无法完成操作')
  await refresh(1)
  assert.equal(await error.count(), 0)
  await button(page, '创建目标').click()
  await editor(page).fill(text)
  await button(page, '仅创建目标').click()
  assert.equal(await error.innerText(), '无法完成操作')
  await button(page, '取消').click()
  await refresh(2)
  assert.equal(await error.count(), 1)
  assert.equal(await error.innerText(), '无法完成操作')
  assert.deepEqual(await page.evaluate(() => [task.reads.length, task.writes]), [3, []])
})

for (const change of ['edit', 'resume']) {
  test(
    'W19-700 a rejected ' + change + ' survives manual and automatic rereads of the same goal',
    async (t) => {
      const goal = { objective: '原目标', status: 'paused', updatedAt: 1, revision: 'a'.repeat(64) }
      const page = await manual(t, { goal })
      const edit = change === 'edit'
      const title = edit ? '编辑目标' : '恢复目标'
      const expected = edit ? /目标未保存/ : /目标操作未执行/
      await page.clock.install()
      await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000))
      await page.evaluate(() => {
        task.props.changeGoal = async (_, fields, onId) => {
          task.writes.push(fields.change)
          onId('refused')
          return { id: 'refused', action: 'goal', state: 'rejected' }
        }
      })
      await button(page, title).click()
      if (edit) await editor(page).fill(text)
      await button(page, '确认' + title).click()
      await page.evaluate(() => task.control())
      const alert = page.getByRole('alert')
      if (edit) {
        await page.evaluate((goal) => task.resolve(1, { hasGoals: true, goal }), goal)
        await button(page, '取消').click()
        assert.match(await alert.innerText(), expected)
      } else {
        await page.evaluate(() => task.reject(1, '核对目标失败'))
        assert.equal(await alert.innerText(), '核对目标失败')
      }
      await button(page, '刷新').click()
      if (!edit) assert.equal(await alert.innerText(), '核对目标失败')
      await page.evaluate((goal) => task.resolve(2, { hasGoals: true, goal }), goal)
      assert.match((await alert.allTextContents()).join(), expected)
      await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
      await page.clock.runFor(500)
      await page.evaluate(
        (goal) => task.resolve(3, { hasGoals: true, goal: { ...goal, tokensUsed: 52 } }),
        goal,
      )
      assert.equal(await page.locator('.progress-body dd').first().innerText(), '52')
      assert.match(await alert.innerText(), expected)
      await button(page, '刷新').click()
      await page.evaluate(
        (goal) => task.resolve(4, { hasGoals: true, goal: { ...goal, updatedAt: 2 } }),
        goal,
      )
      assert.equal(await alert.count(), 0)
      assert.deepEqual(await page.evaluate(() => task.writes), [change])
    },
  )
}
