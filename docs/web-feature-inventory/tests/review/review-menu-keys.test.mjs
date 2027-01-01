import { active, assert, button, field, fromProject, test } from '../harness.mjs'
import { gone, phone, workbench } from '../workbench.mjs'

const { allSessionActions, commonSessionActions } = await fromProject('tests/session-inspection.mjs')
const favorites = ['rename', 'copyId', 'copyResume', 'unarchive', 'delete']
const labels = {
  copyId: '复制会话 ID',
  copyResume: '复制终端恢复命令',
  rename: '重命名',
  unarchive: '恢复归档',
  delete: '永久删除',
}

async function checkMenu(
  { page: p, open, menu, statusFilter, lifecycleWrites, commandWrites },
  archived,
  group,
  input,
) {
  const touch = input === 'tap'
  const common = group === '常用操作'
  const title = archived ? '归档样例' : '项目 A'
  const id = archived ? 'created-1' : 'shared'
  if (archived) await statusFilter.selectOption('archived')
  await open(title)
  const opener = button(p, '当前会话更多操作')
  if (touch) await opener.tap()
  else await opener.click()
  await menu.waitFor()
  const requests = []
  p.on('request', (r) => {
    if (r.method() === 'GET') requests.push(new URL(r.url()).pathname)
  })
  await p.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (text) => window.copies.push(text) },
    })
  })
  // 重新从指定区域取按钮。取消确认后桌面菜单会回到折叠状态。
  async function choose(action) {
    const region = common ? commonSessionActions(menu) : await allSessionActions(menu)
    const target = button(region, labels[action])
    await target.waitFor()
    assert.ok(await target.isEnabled())
    await target.evaluate((el) => {
      window.activated = []
      el.addEventListener(
        'click',
        (event) => {
          const section = el.closest('section').getAttribute('aria-label')
          window.activated.push([
            section,
            el.dataset.action,
            event.isTrusted,
            event.detail === 0 ? 'keyboard' : event.pointerType,
          ])
        },
        { once: true },
      )
    })
    if (input === 'click') {
      await target.click()
      // CHECK review-menu-keys-click
      assert.deepEqual(await p.evaluate(() => window.activated), [['全部操作', action, true, 'mouse']])
    } else if (touch) {
      await target.tap()
      // CHECK review-menu-keys-tap
      assert.deepEqual(await p.evaluate(() => window.activated), [['全部操作', action, true, 'touch']])
    } else {
      await target.focus()
      await active(target)
      if (input === 'Enter') {
        await p.keyboard.press('Enter')
        // CHECK review-menu-keys-enter
        assert.deepEqual(await p.evaluate(() => window.activated), [[group, action, true, 'keyboard']])
      } else {
        assert.equal(input, 'Space')
        await p.keyboard.press('Space')
        // CHECK review-menu-keys-space
        assert.deepEqual(await p.evaluate(() => window.activated), [[group, action, true, 'keyboard']])
      }
    }
  }
  async function copy(action, count) {
    const start = requests.length
    await choose(action)
    await p.waitForFunction((n) => window.copies.length >= n, count)
    await menu.getByText('已' + labels[action], { exact: true }).waitFor()
    const reads = requests.slice(start)
    const status = reads.indexOf('/api/v2/targets/east/status')
    const pending = reads.indexOf('/api/v2/targets/east/pending', status + 1)
    const auth = reads.indexOf('/api/v2/auth/session', action === 'copyId' ? 0 : pending + 1)
    // CHECK review-menu-keys-identity
    assert.ok(auth >= 0)
    if (action === 'copyResume') {
      // CHECK review-menu-keys-resume-chain
      assert.ok(status >= 0 && pending > status && auth > pending)
    }
    const copies = await p.evaluate(() => window.copies)
    assert.equal(copies.length, count)
    assert.ok(await menu.isVisible())
    return copies.at(-1)
  }
  const copiedId = await copy('copyId', 1)
  if (archived) {
    // CHECK review-menu-keys-id-archived
    assert.equal(copiedId, 'created-1')
    assert.equal(await button(menu, labels.copyResume).count(), 0)
  } else {
    // CHECK review-menu-keys-id
    assert.equal(copiedId, 'shared')
    assert.equal(await button(menu, labels.unarchive).count(), 0)
    const linux = await copy('copyResume', 2)
    // CHECK review-menu-keys-linux
    assert.equal(linux, "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared")
    await p.route('**/targets/east/status', (route) =>
      route.fulfill({
        json: {
          targetId: 'east',
          binding: { targetId: 'east', sshPlatform: 'windows', socketPath: 'windows-default' },
        },
      }),
    )
    const windows = await copy('copyResume', 3)
    // CHECK review-menu-keys-windows
    assert.equal(windows, 'codex resume --remote unix:// shared')
  }
  async function inspectAndCancel(action, caption) {
    await choose(action)
    const panel = p.getByRole('dialog', { name: caption, exact: true })
    const cancel = button(panel, '取消')
    await cancel.waitFor()
    assert.equal(await menu.count(), 0)
    assert.equal(await panel.locator('strong').innerText(), title)
    assert.equal(await panel.locator('code').innerText(), id)
    if (action === 'rename') {
      const name = await field(panel, '新名称').inputValue()
      if (archived) {
        // CHECK review-menu-keys-rename-archived
        assert.equal(name, '归档样例')
      } else {
        // CHECK review-menu-keys-rename
        assert.equal(name, '项目 A')
      }
    } else if (action === 'unarchive') {
      // CHECK review-menu-keys-unarchive
      assert.match(await panel.innerText(), /仅恢复历史记录，不会自动开始任务/)
    } else {
      assert.equal(action, 'delete')
      await active(cancel)
      // CHECK review-menu-keys-delete
      assert.match(await panel.innerText(), /永久删除 Codex.*不可撤销/)
      assert.ok(await button(panel, '确认删除').isVisible())
    }
    if (touch) await cancel.tap()
    else await cancel.click()
    await gone(panel)
    await menu.waitFor()
    // CHECK review-menu-keys-cancel
    assert.equal(await menu.locator('.menu-context h2').innerText(), title)
    assert.equal(await button(menu, '展开全部操作').count(), Number(!touch))
    assert.deepEqual(lifecycleWrites, [])
  }
  await inspectAndCancel('rename', '重命名会话')
  if (archived) await inspectAndCancel('unarchive', '恢复归档')
  await inspectAndCancel('delete', '永久删除会话')
  // CHECK review-menu-keys-no-write
  assert.deepEqual([lifecycleWrites, commandWrites], [[], []])
}

for (const archived of [false, true]) {
  for (const group of ['全部操作', '常用操作']) {
    const inputs = group === '全部操作' ? ['Enter', 'Space', 'click', 'tap'] : ['Enter', 'Space']
    for (const input of inputs) {
      const kind = archived ? '归档会话' : '普通会话'
      const gesture = input === 'tap' ? '手机轻点' : input === 'click' ? '桌面点击' : '桌面按 ' + input + ' '
      test(kind + '在' + group + '中' + gesture + '复制并查看管理确认，取消后无写入', () =>
        workbench(
          (ctx) => checkMenu(ctx, archived, group, input),
          {
            holdVersions: () => true,
            ...(input === 'tap' ? phone : {}),
            personal: { revision: 3, settings: { sessionMenuActions: [...favorites] } },
          },
          ({ created, row }) => {
            if (archived)
              created.push({ target: 'west', archived: true, thread: row('created-1', '归档样例') })
          },
        ),
      )
    }
  }
}
