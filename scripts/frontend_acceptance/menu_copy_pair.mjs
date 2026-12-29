// No system clipboard, shell or terminal. Match the synthetic ID and text
// only in memory, without writing them to the controlled browser report.
import { setTimeout as wait } from 'node:timers/promises'
import {
  api,
  auth,
  mode,
  narrow,
  password,
  origin,
  login,
  button,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const rust = mode === 'rust'
const appearance = api + 'appearance',
  session = auth + 'session'
let device
const permit = (q) =>
  q.url() === appearance &&
  q.method() === 'PUT' &&
  q.headers()['x-rc-device'] === device &&
  q.postDataJSON().settings.sessionMenuActions.join() === 'plan,goal,children,copyResume,copyId'
async function run(page, writes, activate, requireArchive = false) {
  await page.addInitScript(() => {
    const copies = { native: [], compat: [], manual: [], mode: 'native' }
    window.copies = copies
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        async writeText(text) {
          copies.native.push(text)
          if (copies.mode === 'compat') {
            copies.focus = document.activeElement
            const selected = document.querySelector('.menu-context h2')
            const range = document.createRange()
            range.selectNodeContents(selected)
            const selection = document.getSelection()
            selection.removeAllRanges()
            selection.addRange(range)
            copies.start = range.startContainer
            copies.end = range.endContainer
            copies.offset = range.endOffset
          }
          if (copies.mode !== 'native') throw Error()
        },
      },
    })
    document.execCommand = (cmd) => {
      const el = document.activeElement
      copies.input = el
      copies.compat.push(
        cmd === 'copy' &&
          el instanceof HTMLTextAreaElement &&
          el.readOnly &&
          el.selectionStart === 0 &&
          el.selectionEnd === el.value.length
          ? el.value
          : null,
      )
      return copies.mode === 'compat'
    }
    window.prompt = (msg, text) => {
      copies.manual.push([msg, text])
      return null
    }
  })
  const init = page.waitForResponse(api + 'targets')
  const prefs = page.waitForResponse((r) => r.url().endsWith('/preferences'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await init).json()).items[0],
    view = await (await prefs).json()
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const endpoint = base + '/status',
    pending = base + '/pending'
  const reads = [],
    headers = []
  page.on('request', (q) => {
    if ([endpoint, pending, session].includes(q.url())) reads.push(q)
  })
  page.on('response', (r) => {
    if ([endpoint, pending, session].includes(r.url())) headers.push(r)
  })
  const row = (title) =>
    page.locator('.thread-entry').filter({ has: page.getByText('alpha ' + title, { exact: true }) })
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const action = (title) => menu.getByRole('region', { name: title, exact: true })
  const main = action('全部操作'),
    common = action('常用操作')
  const close = button(menu, '关闭会话管理'),
    more = button(page, '当前会话更多操作')
  const idLabel = '复制会话 ID',
    commandLabel = '复制终端恢复命令'
  async function open(title) {
    const entry = row(title)
    await entry.waitFor()
    const id = await entry.getAttribute('data-thread-id')
    await activate(entry.locator('.thread-row'))
    await activate(more)
    await button(main, '置顶会话').waitFor()
    const expand = button(main, '展开全部操作')
    if (await expand.isVisible()) await activate(expand)
    await button(main, idLabel).waitFor()
    return id
  }
  async function unconfigured() {
    return page.evaluate(
      async ({ url, device }) => {
        const r = await fetch(url, { headers: { 'x-rc-device': device } })
        const value = await r.json()
        return r.ok && value.revision === 0 && value.settings === null
      },
      { url: appearance, device },
    )
  }
  const original = await open('history')
  const start = writes.length
  const bindings = new Set()
  async function copy(id, section, thread, command, key, fallback = 'native') {
    const label = command ? commandLabel : idLabel
    const control = button(section, label)
    await control.waitFor()
    const mark = reads.length
    await page.evaluate((mode) => {
      window.copies.native.length = window.copies.compat.length = window.copies.manual.length = 0
      window.copies.mode = mode
    }, fallback)
    const arrived = Promise.withResolvers(),
      resume = Promise.withResolvers()
    await page.route(
      session,
      async (route) => {
        if (route.request().method() !== 'GET') return route.fallback()
        const response = await route.fetch({ maxRedirects: 0 })
        arrived.resolve({ q: route.request(), response })
        await resume.promise
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    if (key) {
      await control.focus()
      if (!(await control.evaluate((el) => document.activeElement === el))) throw Error()
      await page.keyboard.press(key)
    } else await activate(control)
    const result = await Promise.race([
      arrived.promise,
      wait(4500, undefined, { ref: false }).then(() => null),
    ])
    if (!result) throw Error('Missing device recheck')
    const verified = await result.response.json()
    const range = reads.slice(mark, reads.indexOf(result.q))
    let expected = thread
    if (command) {
      const status = range.find((q) => q.url() === endpoint)
      const queue = range.find((q) => q.url() === pending && range.indexOf(q) > range.indexOf(status))
      const answer = async (q) => {
        const r = headers.find((r) => r.request() === q)
        if (!r?.ok() || q.headers()['x-rc-device'] !== device) throw Error()
        return r.json()
      }
      const binding = await answer(status),
        sync = await answer(queue)
      if (
        binding.targetId !== target.id ||
        binding.binding.targetId !== target.id ||
        binding.binding.sshPlatform !== 'linux' ||
        !binding.binding.socketPath.startsWith('/') ||
        sync.targetId !== target.id ||
        sync.epoch !== view.epoch ||
        !sync.complete
      )
        throw Error()
      bindings.add(binding.binding.socketPath)
      expected = 'codex resume --remote unix://' + binding.binding.socketPath + ' ' + thread
    } else if (range.some((q) => q.url() === endpoint)) throw Error()
    const authorized =
      result.response.ok() &&
      verified.authenticated &&
      verified.user.username === 'admin' &&
      verified.deviceId === device &&
      (await close.isDisabled()) &&
      (await menu.isVisible()) &&
      (await page.evaluate(
        () => !window.copies.native.length && !window.copies.compat.length && !window.copies.manual.length,
      ))
    if (id === 'W10-062' || id === 'W10-201') {
      check(
        'W10-066',
        authorized &&
          target.manageable &&
          target.connectionState === 'online' &&
          view.targetId === target.id &&
          !!view.epoch,
        '真实设备身份复核回包在途，当前菜单仍存在且不可关闭，页面内复制接口与手动提示均未触发',
      )
    }
    resume.resolve()
    await page.waitForFunction(() => window.copies.native.length === 1)
    await menu.locator('.dialog-close:enabled').waitFor()
    if (fallback !== 'manual') await menu.getByText('已' + label, { exact: true }).waitFor()
    const observed = await page.evaluate(
      ({ expected, manual, mode }) => {
        const c = window.copies
        if (mode === 'compat') {
          const s = document.getSelection()
          if (c.input?.isConnected || document.activeElement !== c.focus || s.rangeCount !== 1) return false
          const range = s.getRangeAt(0)
          if (
            c.offset <= 0 ||
            range.startContainer !== c.start ||
            range.endContainer !== c.end ||
            range.startOffset !== 0 ||
            range.endOffset !== c.offset
          )
            return false
        }
        if (mode !== 'native' && c.input?.isConnected) return false
        return (
          c.native.length === 1 &&
          c.native[0] === expected &&
          (mode === 'native' ? !c.compat.length : c.compat.length === 1 && c.compat[0] === expected) &&
          (mode !== 'manual'
            ? !c.manual.length
            : c.manual.length === 1 && c.manual[0][0] === manual && c.manual[0][1] === expected)
        )
      },
      { expected, manual: '请手动' + label, mode: fallback },
    )
    const source = section === main ? '全部操作' : '常用操作'
    check(
      id,
      authorized &&
        observed &&
        (await menu.isVisible()) &&
        (await close.isEnabled()) &&
        (await control.isVisible()) &&
        (await menu.locator('textarea').count()) === 0 &&
        reads.slice(mark).filter((q) => q.url() === session).length === 1 &&
        (command ? bindings.size === 1 : true),
      source +
        (key || (narrow ? '轻点' : '点击')) +
        '，同设备复核后' +
        (command ? '依据 Linux 固定端点和同代次待办核定恢复文本' : '仅复制原始编号') +
        '，' +
        (fallback === 'native'
          ? '页面内捕获唯一准确文本，菜单提示成功'
          : fallback === 'compat'
            ? '浏览器接口拒绝，兼容选择范围恰为所需文本并恢复'
            : '两种复制接口均拒绝，手动提示保留准确文本'),
    )
  }
  await copy(narrow ? 'W10-201' : 'W10-062', main, original, false)
  await copy(narrow ? 'W10-203' : 'W10-064', main, original, true)
  if (!narrow) {
    for (const [key, id, cmd, short] of [
      ['Enter', 'W10-292', 'W10-294', 'W10-312'],
      ['Space', 'W10-293', 'W10-295', 'W10-313'],
    ]) {
      await copy(id, main, original, false, key)
      await copy(cmd, main, original, true, key)
      await copy(short, common, original, true, key)
    }
  }
  await copy('W10-067', main, original, false, undefined, 'compat')
  await copy('W10-068', main, original, false, undefined, 'manual')
  await copy('W10-069', main, original, true, undefined, 'manual')
  if (!narrow) {
    await activate(button(menu, '编辑常用操作'))
    const editor = menu.locator('.session-menu-editor')
    await activate(button(editor, '添加复制会话 ID'))
    const saved = page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT')
    saved.catch(() => undefined)
    await activate(button(editor, '保存'))
    const r = await saved
    if (rust) {
      await editor.getByRole('alert').waitFor()
      await activate(button(editor, '取消'))
      check(
        'FE4.shortcuts.blocked',
        r.status() === 422 && !(await button(common, idLabel).count()),
        'Rust H016 拒绝保存常用复制编号，取消后没有新增入口',
      )
    } else {
      await button(common, idLabel).waitFor()
      if (!r.ok() || !(await r.json()).settings.sessionMenuActions.includes('copyId')) throw Error()
      await copy('W10-310', common, original, false, 'Enter')
      await copy('W10-311', common, original, false, 'Space')
    }
  }
  // Lose delivery of a real status response. No stale endpoint is usable.
  let lost = 0
  const stop = async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== device) return route.fallback()
    const answer = await route.fetch({ maxRedirects: 0 })
    if (answer.ok() && (await answer.json()).targetId === target.id) lost++
    await route.abort('failed')
  }
  await page.route(endpoint, stop)
  const started = performance.now()
  await page.evaluate(() => {
    const c = window.copies
    c.native.length = c.compat.length = c.manual.length = 0
  })
  await activate(button(main, commandLabel))
  const alert = menu.getByRole('alert')
  await alert.waitFor({ timeout: 17000 })
  await page.unroute(endpoint, stop)
  check(
    'FE4.copy.unavailable',
    lost >= 2 &&
      !!(await alert.innerText()).trim() &&
      performance.now() - started >= 11500 &&
      (await page.evaluate(() => {
        const c = window.copies
        return !c.native.length && !c.compat.length && !c.manual.length
      })) &&
      (await close.isEnabled()),
    'H079 回包持续丢失，重试至读取时限后原菜单报错并可关闭，未触发复制或手动提示。未模拟端点绑定错误',
  )
  await activate(close)
  if (narrow) await activate(button(page, '返回会话列表'))
  const list = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
  )
  list.catch(() => undefined)
  await sessionFilter(page, 'status').selectOption('archived')
  const reply = await list
  const snapshot = await reply.json()
  if (rust && !requireArchive) {
    await page.locator('.thread-list').getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'FE4.copy.archive.blocked',
      reply.status() === 422 &&
        snapshot.code === 'NOT_IMPLEMENTED' &&
        snapshot.phase === 'before_dispatch' &&
        !(await menu.count()) &&
        !(await more.count()),
      'Rust H080 无归档目录，未进入复制或借用原普通菜单',
    )
  } else {
    const archived = await open('archived')
    if (
      original === archived ||
      !reply.ok() ||
      snapshot.threads[0].id !== archived ||
      (await button(menu, commandLabel).count())
    )
      throw Error()
    await copy(narrow ? 'W10-202' : 'W10-063', main, archived, false)
    if (!narrow) {
      await copy('W10-302', main, archived, false, 'Enter')
      await copy('W10-303', main, archived, false, 'Space')
      if (requireArchive && rust) {
        check(
          'FE11.archives.copy.blocked',
          (await unconfigured()) &&
            !(await button(common, idLabel).count()) &&
            (await button(main, idLabel).isEnabled()),
          '归档行的完整菜单允许复制编号。H016 拒绝保存后 H015 仍为未配置的初始版本，常用区没有复制项',
        )
      } else {
        await copy('W10-320', common, archived, false, 'Enter')
        await copy('W10-321', common, archived, false, 'Space')
      }
    }
  }
  check(
    'FE4.copy.boundary',
    writes.length === start + Number(!narrow) &&
      writes.slice(start).every((url) => url === appearance) &&
      bindings.size === 1,
    '只在桌面按需保存一次常用入口，未发送命令、终端或会话写入',
  )
}
export { run, permit }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
