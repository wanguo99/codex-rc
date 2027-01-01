// Only the disposable alpha SSH target changes. Its first in-flight directory
// refresh is delayed past a real disconnect and fresh credential verification.
import { setTimeout as wait } from 'node:timers/promises'
import { appendFile } from 'node:fs/promises'
import {
  api,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const { select, permit } = readerAccess()
const query = (r) => new URL(r.url()).searchParams
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const all = (await (await targets).json()).items
  const alpha = all.find((t) => t.label === 'alpha'),
    beta = all.find((t) => t.label === 'beta')
  const base = (t) => api + 'targets/' + encodeURIComponent(t.id)
  const models = (t) => base(t) + '/models?'
  const dirs = (t) => base(t) + '/directories'
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  await page.locator('.thread-entry').nth(3).waitFor()
  const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
  const control = (name) => button(dialog, name)
  const open = button(page, '新建会话')
  const picker = dialog.getByLabel('新建会话连接')
  const title = dialog.getByLabel('会话名（可选）')
  const choice = control('工作目录'),
    submit = control('创建会话')
  const model = dialog.getByLabel('初始模型', { exact: true }),
    effort = dialog.getByLabel('推理强度', { exact: true })
  const unavailable = dialog.getByText(/模型列表不可用，将沿用设备默认设置/)
  const choose = control('选择此目录')
  const valid = (q) => q.method() === 'GET' && q.headers()['x-rc-device'] === deviceId
  const calls = []
  page.on('request', (q) => {
    if (all.some((t) => q.url().startsWith(models(t)) || q.url().startsWith(dirs(t)))) calls.push(q)
  })
  const catalog = async (r, t, label = t.label) => {
    const data = await r.json()
    return (
      r.ok() &&
      valid(r.request()) &&
      r.url().startsWith(models(t)) &&
      !!query(r).get('epoch') &&
      (rust
        ? r.headers()['x-rc-stub'] === 'true' && !data.available && !data.items.length
        : data.available && data.items.map((i) => i.model).join() === 'choice-' + label)
    )
  }
  const field = async (label) => {
    await (rust ? unavailable : model).waitFor()
    return rust
      ? !(await model.count()) && !(await effort.count())
      : (await model.locator('option').allTextContents()).join() === '沿用设备默认,Choice ' + label &&
          (await model.inputValue()) === '' &&
          (await effort.inputValue()) === ''
  }
  function next(url, test = () => true) {
    const found = page.waitForResponse((r) => r.url().startsWith(url) && test(r), { timeout: 18000 })
    found.catch(() => undefined)
    return found
  }
  async function opened(t, trigger) {
    const changed = next(models(t))
    await trigger()
    const r = await changed
    await picker.waitFor()
    return (
      (await catalog(r, t)) &&
      (await field(t.label)) &&
      (await picker.inputValue()) === t.id &&
      (await picker.locator('option:checked').innerText()) === t.label &&
      t.manageable &&
      t.connectionState === 'online' &&
      (await choice.isEnabled()) &&
      (await submit.isDisabled())
    )
  }
  if (!narrow) {
    const selected = row('alpha history')
    select(base(alpha), await selected.getAttribute('data-thread-id'))
    await activate(selected.locator('.thread-row'))
    await page.getByRole('heading', { name: 'alpha history', exact: true }).waitFor()
    const ok = await opened(alpha, () => activate(open))
    check(
      'W10-010',
      ok && calls.length === 1 && all.length === 2 && (await picker.locator('option').count()) === 3,
      '未按设备筛选，两台可用连接中按当前预览的历史会话选择 alpha，仅读本目标的模型',
    )
    await activate(control('关闭新建会话'))
  }
  const device = sessionFilter(page, 'device')
  await device.selectOption(beta.id)
  await row('alpha current').waitFor({ state: 'detached' })
  const mark = calls.length
  const ok = await opened(beta, () => activate(open))
  check(
    'W10-009',
    ok &&
      calls.length === mark + 1 &&
      all.length === 2 &&
      (await device.inputValue()) === beta.id &&
      (await picker.locator('option').count()) === 3,
    '两台管理设备都可用，筛选 beta 后打开新建表单，预选该设备且只查一次对应代次的模型',
  )
  const betaEpoch = query(calls.at(-1)).get('epoch')
  await title.fill('Kept across changes')
  async function setModel(label) {
    if (rust) return
    await model.selectOption('choice-' + label)
    await effort.selectOption('medium')
  }
  await setModel('beta')
  const radio = (label) => dialog.getByRole('radio', { name: new RegExp('/workspace/' + label) }).first()
  const paths = () => dialog.locator('.workspace-choice small').allTextContents()
  async function folders(t, epoch) {
    const folders = next(dirs(t))
    await activate(choice)
    const r = await folders,
      data = await r.json()
    await radio(t.label).waitFor()
    if (
      !valid(r.request()) ||
      !r.ok() ||
      data.epoch !== epoch ||
      data.targetId !== t.id ||
      !(await paths()).every((cwd) => cwd === '/workspace/' + t.label)
    )
      throw Error()
    await activate(radio(t.label))
    await activate(choose)
    await picker.waitFor()
    return (await choice.innerText()).includes('/workspace/' + t.label) && (await submit.isEnabled())
  }
  const chosenBeta = await folders(beta, betaEpoch)
  const configured = rust
    ? await unavailable.isVisible()
    : (await model.inputValue()) === 'choice-beta' && (await effort.inputValue()) === 'medium'
  const switched = await opened(alpha, () => picker.selectOption(alpha.id))
  const alphaEpoch = query(calls.at(-1)).get('epoch')
  check(
    'W10-013',
    switched && (await title.inputValue()) === 'Kept across changes' && !!alphaEpoch,
    '改选 alpha 后显示目标名称，保留输入标题，读取新目标当前代次模型。' +
      (rust
        ? 'Rust 只返回占位，显示沿用设备默认提示'
        : (mode === 'rust' ? 'Rust' : 'Python') + ' 列出新设备模型'),
  )
  check(
    'W11-019',
    chosenBeta &&
      (await choice.innerText()).trim() === '请选择目录' &&
      (await submit.isDisabled()) &&
      (await folders(alpha, alphaEpoch)),
    'beta 已选常用路径在切换后清空，创建禁用，主动打开选择器后仅可选 alpha 当前目录',
  )
  async function pause(match) {
    const arrived = Promise.withResolvers(),
      resume = Promise.withResolvers(),
      done = Promise.withResolvers()
    await page.route(
      match,
      async (route) => {
        if (!valid(route.request())) return route.fallback()
        const response = await route.fetch({ maxRedirects: 0 })
        arrived.resolve(response)
        await resume.promise
        await route.fulfill({ response })
        done.resolve()
      },
      { times: 1 },
    )
    return {
      arrived: arrived.promise,
      async release() {
        resume.resolve()
        await done.promise
        await wait(100)
      },
    }
  }
  const held = await pause((url) => url.href.startsWith(models(beta)))
  await picker.selectOption(beta.id)
  const old = await held.arrived
  const waiting = await dialog.getByText('正在读取可用模型…', { exact: true }).isVisible()
  const restored = await opened(alpha, () => picker.selectOption(alpha.id))
  await held.release()
  const oldData = await old.json()
  check(
    'W10-015',
    configured &&
      waiting &&
      restored &&
      old.ok() &&
      query(old).get('epoch') === betaEpoch &&
      (rust ? !oldData.available : oldData.items[0].model === 'choice-beta') &&
      (await field('alpha')) &&
      (await choice.innerText()).trim() === '请选择目录' &&
      (await submit.isDisabled()) &&
      (await title.inputValue()) === 'Kept across changes',
    '已选目录和模型状态随切换清空，迟到的 beta 模型回包不回填。' +
      (rust
        ? 'Rust 未提供模型选择，校验默认提示'
        : (mode === 'rust' ? 'Rust' : 'Python') + ' 原模型与推理值均清空'),
  )
  await setModel('alpha')
  const chosenAlpha = await folders(alpha, alphaEpoch)
  const delayed = await pause(dirs(alpha))
  await activate(choice)
  const oldPage = await delayed.arrived
  const newModels = next(models(alpha), (r) => query(r).get('epoch') !== alphaEpoch)
  const renewed = next(dirs(alpha))
  await appendFile(process.env.FE4_ROTATE_MARKER, '.')
  const m = await newModels
  const d = await renewed
  const fresh = await d.json(),
    prior = await oldPage.json()
  await radio('renewed').waitFor()
  await delayed.release()
  check(
    'W11-020',
    chosenAlpha &&
      d.ok() &&
      valid(d.request()) &&
      oldPage.ok() &&
      prior.epoch === alphaEpoch &&
      prior.targetId === alpha.id &&
      prior.paths.includes('/workspace/alpha') &&
      fresh.paths.includes('/workspace/renewed') &&
      (await radio('renewed').isVisible()) &&
      fresh.epoch !== alphaEpoch &&
      fresh.epoch === query(m).get('epoch') &&
      fresh.targetId === alpha.id &&
      (await paths()).every((p) => p === '/workspace/renewed') &&
      !(await radio('alpha').count()) &&
      (await choose.isDisabled()),
    '目录选择期间真实断开并核验新凭据，新代次自动重读常用目录，旧页晚到时新路径不变且没有代选',
  )
  await activate(control('取消选择目录'))
  await picker.waitFor()
  check(
    'W10-016',
    (await catalog(m, alpha, 'renewed')) &&
      (await field('renewed')) &&
      (await picker.inputValue()) === alpha.id &&
      (await title.inputValue()) === 'Kept across changes' &&
      (await choice.innerText()).trim() === '请选择目录' &&
      (await submit.isDisabled()) &&
      writes.every((url) => !url.endsWith('/threads')),
    '连接重建后保留标题，原路径失效，只读新代次模型，未提交创建。' +
      (rust
        ? 'Rust 仍返回不可用占位'
        : (mode === 'rust' ? 'Rust' : 'Python') + ' 选项更新且未继承模型和推理'),
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
