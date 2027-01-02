import assert from 'node:assert/strict'
import { api, narrow, password, origin, button, login, fixture, pair, check } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const endpoint = api + 'prompts'
const first = '保存第一条'
const second = '第二设备编辑'
const draft = '保留的消息草稿'
const permitted = new Set([first, second])
const exact = (a, b) => JSON.stringify(a) === JSON.stringify(b)

async function device(name, visit) {
  const { select, permit } = readerAccess()
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const requests = []
      page.on('request', (req) => {
        if (req.url() === endpoint) requests.push(req.method())
      })
      const response = (method) =>
        page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
      await page.goto(origin)
      const [initial, found] = await Promise.all([
        page.waitForResponse(api + 'targets'),
        response('GET'),
        login(page, 'admin', password, activate),
      ])
      const target = (await initial.json()).items[0]
      const state = await found.json()
      check(
        'W15-121.' + name,
        found.ok() && state.revision === 0 && exact(state.items, []) && exact(requests, ['GET']),
        '独立设备首次进入同一临时账户，主动只读一次空提示词库',
      )

      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      await row.waitFor()
      select(api + 'targets/' + encodeURIComponent(target.id), await row.getAttribute('data-thread-id'))
      await activate(row)
      await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
      const input = page.getByLabel('会话消息输入', { exact: true })
      await input.fill('  ' + draft + '  ')
      await page.locator('button.send:enabled').waitFor()
      const opener = button(page, '常用提示词')
      const panel = page.getByRole('dialog', { name: '常用提示词' })
      const choices = panel.locator('.template-choice')
      const editor = panel.getByLabel('新的常用提示词')
      const add = panel.locator('.template-add')
      const submit = button(panel, '添加')
      const [fresh] = await Promise.all([response('GET'), activate(opener)])
      await panel.waitFor()
      assert.equal(fresh.status(), 200)
      await panel.locator('.template-add:enabled').waitFor()
      check(
        'W15-137.' + name,
        exact(requests, ['GET', 'GET']) && (await choices.count()) === 0,
        '显式打开提示词时刷新一次，列表为空，未提交消息',
      )
      let editNumber = 0
      async function edit(text) {
        await activate(add)
        await editor.waitFor()
        check(
          'W15-155.' + name + ++editNumber,
          (await editor.inputValue()) === draft && (await input.inputValue()) === '  ' + draft + '  ',
          '编辑器预填去空白后的草稿副本，原消息仍在',
        )
        await editor.fill(text)
      }
      async function save(trigger, revision, items, status = 200) {
        const offset = requests.length
        const [result, read] = await Promise.all([
          response('PUT'),
          status === 409 ? response('GET') : null,
          trigger(),
        ])
        assert.equal(result.status(), status)
        assert.deepEqual(result.request().postDataJSON(), { revision, items })
        const current = read ?? result
        assert.ok(current.ok())
        const value = await current.json()
        assert.deepEqual(requests.slice(offset), read ? ['PUT', 'GET'] : ['PUT'])
        return value
      }
      await visit({
        page,
        activate,
        editor,
        input,
        edit,
        submit,
        save,
        choices,
        panel,
        add,
        requests,
        response,
      })
      await page.keyboard.press('Escape')
      await panel.waitFor({ state: 'hidden' })
      check(
        'W15-146.' + name,
        (await input.inputValue()) === '  ' + draft + '  ' &&
          !writes.some((url) => url.endsWith('/messages')),
        'Esc 关闭提示词，原草稿未被改变，无消息提交',
      )
    },
    (req) => {
      if (req.method() !== 'PUT' || req.url() !== endpoint) return permit(req)
      const body = req.postDataJSON()
      return (
        exact(Object.keys(body).sort(), ['items', 'revision']) &&
        Number.isSafeInteger(body.revision) &&
        body.revision >= 0 &&
        body.revision <= 4 &&
        Array.isArray(body.items) &&
        body.items.length <= 2 &&
        body.items.every((item) => permitted.has(item))
      )
    },
  )
}

await pair(() =>
  device('A', async (a) => {
    await a.edit(first)
    await device('B', async (b) => {
      await b.edit(second)
      let value = await a.save(() => a.activate(a.submit), 0, [first])
      await a.choices.first().waitFor()
      check(
        'W15-128',
        value.revision === 1 && exact(value.items, [first]) && (await a.editor.count()) === 0,
        '设备 A 用修订 0 保存完整有序数组，返回修订 1 和相同条目，关闭新增表单',
      )
      value = await b.save(() => b.activate(b.submit), 0, [second], 409)
      await b.panel.getByText('提示词已更新，请核对列表后重新保存。').waitFor()
      check(
        'W15-130',
        value.revision === 1 && exact(value.items, [first]) && exact(b.requests.slice(2), ['PUT', 'GET']),
        '设备 B 旧修订写入收到 409，只读回一次且没有重发',
      )
      check(
        'W15-132',
        (await b.editor.inputValue()) === second && exact(await b.choices.allTextContents(), [first]),
        '另一端保存后列表更新，当前设备独立编辑文本和明确冲突提示仍在',
      )
      value = await b.save(() => b.activate(b.submit), 1, [first, second])
      await b.panel.getByText('已添加。', { exact: true }).waitFor()
      check(
        'W15-165',
        value.revision === 2 && exact(value.items, [first, second]) && (await b.editor.count()) === 0,
        '明确重提后使用新修订追加至末尾，收到确认才退回列表',
      )
      await a.edit(second)
      value = await a.save(() => a.activate(a.submit), 1, [first, second], 409)
      await a.panel.getByText('已添加。', { exact: true }).waitFor()
      check(
        'W15-131',
        value.revision === 2 &&
          exact(value.items, [first, second]) &&
          (await a.editor.count()) === 0 &&
          exact(await a.choices.allTextContents(), [first, second]),
        '旧修订冲突后只回读一次，顺序和内容完全一致才显示已添加',
      )
      value = await a.save(() => a.choices.last().press('ArrowUp'), 2, [second, first])
      await a.panel.locator('.template-remove:enabled').first().waitFor()
      check(
        'W15-170',
        value.revision === 3 && exact(await a.choices.allTextContents(), [second, first]),
        '上方向键将末项前移一位，修订变为 3',
      )
      value = await a.save(() => a.activate(button(a.panel, '移除常用提示词').last()), 3, [second])
      await a.panel.locator('.template-add:enabled').waitFor()
      check(
        'W15-168',
        value.revision === 4 &&
          exact(await a.choices.allTextContents(), [second]) &&
          (await a.add.evaluate((el) => document.activeElement === el)),
        '按索引移除最后一项并把焦点交回新增入口',
      )
      value = await a.save(() => a.activate(button(a.panel, '清空常用提示词')), 4, [])
      await a.panel.getByText(/暂无常用提示词/).waitFor()
      check(
        'W15-169',
        value.revision === 5 && exact(value.items, []) && (await a.choices.count()) === 0,
        '清空写入合法空数组，确认后无残留项目',
      )
      const fresh = b.response('GET')
      await b.page.evaluate(() => window.dispatchEvent(new Event('online')))
      const updated = await (await fresh).json()
      await b.panel.getByText(/暂无常用提示词/).waitFor()
      check(
        'W15-122',
        updated.revision === 5 &&
          exact(updated.items, []) &&
          exact(b.requests.slice(2), ['PUT', 'GET', 'PUT', 'GET']),
        '第二设备收到合成 online 后读回相同空数组和修订，无额外写入',
      )
    })
  }),
)
