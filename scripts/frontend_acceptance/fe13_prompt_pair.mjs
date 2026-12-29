// Both devices use their own authenticated browser context. Delay delivery,
// never change the HTTP payload, response status, or order of server writes.
import assert from 'node:assert/strict'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const endpoint = api + 'prompts'
const library = ['原始条目', '第一端后续', '第二端后续']
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

async function device(index, visit) {
  const { select, permit } = readerAccess()
  const allowed = (req) => {
    if (req.url() !== endpoint || req.method() !== 'PUT') return permit(req)
    const body = req.postDataJSON()
    return (
      same(Object.keys(body).sort(), ['items', 'revision']) &&
      [0, index].includes(body.revision) &&
      same(body.items, library.slice(0, body.revision + 1))
    )
  }
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const traffic = []
      page.on('request', (r) => {
        if (r.url() === endpoint) traffic.push(r.method())
      })
      const response = (method) =>
        page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
      await page.goto(origin)
      const [targets, initial, session] = await Promise.all([
        page.waitForResponse(api + 'targets'),
        response('GET'),
        login(page, 'admin', password, activate),
      ])
      assert.deepEqual(await initial.json(), { revision: 0, items: [] })
      const target = (await targets.json()).items[0]
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      await row.waitFor()
      select(api + 'targets/' + encodeURIComponent(target.id), await row.getAttribute('data-thread-id'))
      await activate(row)
      await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
      const draft = page.getByLabel('会话消息输入', { exact: true })
      await draft.fill('保留消息草稿')
      const panel = page.getByRole('dialog', { name: '常用提示词' })
      const editor = panel.getByLabel('新的常用提示词')
      const submit = button(panel, '添加')
      const choices = panel.locator('.template-choice')
      const [fresh] = await Promise.all([response('GET'), activate(button(page, '常用提示词'))])
      assert.deepEqual(await fresh.json(), { revision: 0, items: [] })
      await activate(panel.locator('.template-add'))
      await editor.fill(library[0])
      // Device 1 owns the first commit. Device 2 submits the exact same set at
      // revision zero and therefore needs the ordinary 409 verification GET.
      async function start() {
        const conflict = index === 2
        await page.evaluate(
          ({ endpoint, method }) => {
            const send = window.fetch.bind(window)
            const held = new Promise((resolve) => {
              window.releasePrompt = resolve
            })
            window.fetch = async (url, init) => {
              const reply = await send(url, init)
              if (new URL(url, location.href).href === endpoint && init.method === method) {
                window.fetch = send
                window.promptHeld = true
                await held
              }
              return reply
            }
          },
          { endpoint, method: conflict ? 'GET' : 'PUT' },
        )
        const [write, read] = await Promise.all([
          response('PUT'),
          conflict ? response('GET') : null,
          activate(submit),
        ])
        assert.equal(write.status(), conflict ? 409 : 200)
        assert.equal(write.request().headers()['x-rc-device'], session.deviceId)
        assert.deepEqual(write.request().postDataJSON(), { revision: 0, items: [library[0]] })
        await page.waitForFunction(() => window.promptHeld === true)
        assert.ok((await submit.isDisabled()) && (await editor.isEditable()))
        await editor.fill(library[index])
        return read ?? write
      }
      async function release() {
        await page.evaluate(() => window.releasePrompt())
        await panel.locator('.template-remove:enabled').waitFor()
        return (
          (await editor.count()) === 1 &&
          (await editor.inputValue()) === library[index] &&
          (await editor.evaluate((el) => document.activeElement === el)) &&
          (await submit.isEnabled()) &&
          !(await panel.getByText('已添加。', { exact: true }).count()) &&
          same(await choices.allTextContents(), [library[0]])
        )
      }
      async function save() {
        if (index === 2) {
          const [update] = await Promise.all([
            response('GET'),
            page.evaluate(() => window.dispatchEvent(new Event('online'))),
          ])
          assert.deepEqual(await update.json(), { revision: 2, items: library.slice(0, 2) })
          await panel.getByText(library[1], { exact: true }).waitFor()
          assert.equal(await editor.inputValue(), library[index])
        }
        const [result] = await Promise.all([response('PUT'), activate(submit)])
        const items = library.slice(0, index + 1)
        assert.deepEqual(result.request().postDataJSON(), { revision: index, items })
        assert.deepEqual(await result.json(), { revision: index + 1, items })
        await panel.getByText('已添加。', { exact: true }).waitFor()
        check(
          'W15-165.followup' + index,
          same(await choices.allTextContents(), items) &&
            !(await editor.count()) &&
            same(
              traffic,
              index === 1 ? ['GET', 'GET', 'PUT', 'PUT'] : ['GET', 'GET', 'PUT', 'GET', 'GET', 'PUT'],
            ),
          '用户主动提交后列表与已核对修订及顺序一致，表单退出且无自动重发',
        )
      }
      await visit({ start, release, save, id: session.deviceId })
      await page.keyboard.press('Escape')
      await panel.waitFor({ state: 'hidden' })
      assert.equal(await draft.inputValue(), '保留消息草稿')
      assert.equal(writes.filter((url) => url.endsWith('/messages')).length, 0)
    },
    allowed,
  )
}

await pair(() =>
  device(1, (a) =>
    device(2, async (b) => {
      assert.notEqual(a.id, b.id)
      const directResponse = await a.start()
      const recoveredResponse = await b.start()
      const [direct, recovered] = await Promise.all([a.release(), b.release()])
      for (const response of [directResponse, recoveredResponse]) {
        assert.deepEqual(await response.json(), { revision: 1, items: [library[0]] })
      }
      check('W15-158.direct', direct, '正确的 PUT 回执只更新账号库，后来输入的文字与焦点保留')
      check('W15-131.recheck', recovered, '另一设备遇到 409，读回确认同一有序列表，保留核对期间的新输入')
      await a.save()
      await b.save()
    }),
  ),
)
