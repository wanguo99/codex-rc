import assert from 'node:assert/strict'
import { api, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, settings, closeSettings } from './status_controls_pair.mjs'

const s = {}
const ids = new Set()
let expected
function allow(req) {
  if (permit(s, req)) return true
  if (mode !== 'python' || !expected || req.method() !== 'PATCH' || req.url() !== s.path + '/settings')
    return false
  const { operationId, connectionEpoch, ...fields } = req.postDataJSON()
  if (!operationId || ids.has(operationId) || connectionEpoch !== s.epoch) return false
  try {
    assert.deepEqual(fields, expected)
  } catch {
    return false
  }
  ids.add(operationId)
  expected = null
  return true
}

// Delay the original request in this page. No route, body, credentials or
// returned receipt are replaced. The context rejects every unarmed mutation.
async function hold() {
  await s.page.evaluate((url) => {
    if (new URL(url).origin !== location.origin) throw Error('unexpected path')
    const original = window.fetch
    let release
    const wait = new Promise((resolve) => {
      release = resolve
    })
    const gate = {
      count: 0,
      release() {
        window.fetch = original
        release()
      },
    }
    window.settingsGate = gate
    window.fetch = async (...args) => {
      if (
        typeof args[0] === 'string' &&
        new URL(args[0], location.origin).href === url &&
        args[1]?.method === 'PATCH'
      ) {
        gate.count++
        await wait
      }
      return original(...args)
    }
  }, s.path + '/settings')
}
async function pending(key) {
  const { page, settings: view, apply } = s
  try {
    await apply.press(key)
    await page.waitForFunction(() => window.settingsGate.count === 1)
    const locked = async () =>
      (await view.isVisible()) &&
      (await view
        .locator('select,button')
        .evaluateAll((nodes) => nodes.length === 8 && nodes.every((node) => node.disabled))) &&
      (await page.evaluate(() => window.settingsGate.count === 1)) &&
      !ids.size
    await apply.evaluate((el) => el.click())
    check(
      'W20-201',
      await locked(),
      '实际设置请求暂缓派发，三个选择器、快速档位、两项应用和两个关闭按钮锁定，重复点击仍只有一次尝试',
    )
    await page.keyboard.press('Escape')
    check('W20-202', await locked(), '保存进行中按 Esc，面板及单个在途请求仍保留')
    if (narrow) await page.touchscreen.tap(4, 4)
    else await page.mouse.click(4, 4)
    check('W20-203', await locked(), '保存中在外侧按下和释放主指针，面板未关闭也未触发第二次请求')
  } finally {
    await page.evaluate(() => window.settingsGate.release())
  }
}
async function update(code, key, fields, first = false) {
  const permission = !!fields.permissions
  const { page, requests, path, base, apply, applyPolicy } = s
  const url = path + '/settings'
  const start = ids.size
  if (first) await hold()
  const reads = requests.length
  expected = fields
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.request().method() === 'PATCH' && r.url() === url),
    first ? pending(key) : (permission ? applyPolicy : apply).press(key),
  ])
  const receipt = await response.json()
  await s.settings.waitFor({ state: 'detached' })
  // Confirmed writes invalidate the old control before the workspace refresh.
  // A keyboard gesture on a still-disabled launcher is intentionally ignored.
  await s.strip.locator('.model-control:not(:disabled)').first().waitFor()
  if (permission)
    await s.strip
      .locator('.permission-control[title="权限 ' + fields.permissions + '"]')
      .waitFor({ state: 'attached' })
  const slice = requests.slice(reads)
  const write = slice.indexOf(url)
  const valid =
    response.ok() &&
    !expected &&
    ids.size === start + 1 &&
    receipt.targetId === s.base.split('/').at(-1) &&
    receipt.threadId === s.id &&
    receipt.operationId === [...ids].at(-1) &&
    receipt.action === (permission ? 'permissions' : 'settings') &&
    receipt.state === 'confirmed' &&
    [path + '/control', base + '/operations', api + 'targets'].every(
      (p) => slice.includes(p) && slice.indexOf(p) < write,
    )
  check(
    code,
    valid,
    key +
      (permission
        ? ' 应用命名权限，未携带模型、推理或快速档位草案'
        : ' 应用选定模型与受支持强度，不夹带权限') +
      '。已见控制、操作和在线目标复读及唯一同域确认回执',
  )
  return receipt
}

async function changes() {
  const { fast, profile, choice, effort, activate, model, strength, applyPolicy } = s
  const speed = async (on) => (await fast.getAttribute('aria-checked')) === String(on)
  const count = () =>
    s.requests.filter(
      (u) => u === s.path + '/models' || u === s.path + '/permission-profiles' || u === s.path + '/settings',
    ).length
  const initial = count()
  await choice.press('ArrowDown')
  check(
    'W20-147',
    (await choice.inputValue()) === 'demo-next' &&
      (await effort.inputValue()) === 'medium' &&
      (await fast.isDisabled()) &&
      count() === initial,
    '方向下选择下一模型，本地联动默认强度及快速档位，无目录或写入请求',
  )
  await choice.press('ArrowUp')
  check(
    'W20-148',
    (await choice.inputValue()) === 'demo' &&
      (await effort.inputValue()) === 'low' &&
      (await fast.isEnabled()) &&
      count() === initial,
    '方向上选择前一模型，本地恢复当前默认强度和快速档位能力',
  )
  await activate(fast)
  assert.ok(await speed(true))
  await choice.selectOption('demo-next')
  assert.ok((await speed(false)) && (await fast.isDisabled()))
  assert.deepEqual(await effort.locator('option').allTextContents(), ['low', 'medium', 'high'])
  if (narrow) {
    await effort.tap()
    await effort.selectOption('high')
  } else await effort.press('ArrowDown')
  assert.equal(await effort.inputValue(), 'high')
  await profile.selectOption('fixture-other')
  const first = await update('W20-191', 'Enter', { model: 'demo-next', effort: 'high' }, true)
  check(
    narrow ? 'W20-156' : 'W20-157',
    first.state === 'confirmed' && ids.size === 1,
    narrow
      ? '按目录顺序提供真实强度，窄屏点按后通过选项接口选择 high，提交字段一致，未验证系统选择器'
      : '用方向键选择目录支持的 high，提交字段与实际选择一致',
  )
  check(
    'W20-247',
    !s.writesOnly().some((url) => url !== s.path + '/settings') && ids.size === 1,
    '临时启用快速档再更换普通模型，只提交模型及强度，未提交 serviceTier 或权限字段',
  )
  await s.page.getByRole('button', { name: '模型与权限：demo-next', exact: true }).waitFor()
  await settings(s, model, 'Enter')
  check(
    'W20-204',
    (await choice.inputValue()) === 'demo-next' &&
      (await effort.inputValue()) === 'high' &&
      (await speed(false)) &&
      (await profile.inputValue()) === 'fixture-current',
    '已确认设置关闭窗口，重开回显新模型与强度，未选中的设置不受影响',
  )
  await choice.selectOption('demo')
  await activate(fast)
  assert.ok(await speed(true))
  await update('W20-192', 'Space', { model: 'demo', effort: 'low', serviceTier: 'fixture-fast' })
  await s.page.getByRole('button', { name: '模型与权限：demo', exact: true }).waitFor()
  await settings(s, strength, 'Enter')
  check(
    'W20-159',
    ids.size === 2 && (await speed(true)),
    '按混合大小写名称 fAsT 识别自定义档位，提交原始 ID，重读后仍开启',
  )
  check(
    'W20-160',
    (await fast.innerText()) === 'Fast 开启' && (await speed(true)) && (await choice.inputValue()) === 'demo',
    '当前自定义档位与目录 ID 一致，辅助状态与可见开关均为开启',
  )
  await choice.selectOption('demo-next')
  await profile.press('ArrowDown')
  check(
    'W20-180',
    (await profile.inputValue()) === 'fixture-next' && (await applyPolicy.isEnabled()) && ids.size === 2,
    '键盘选择权限目录中的下一允许项，尚未派发',
  )
  await update('W20-195', 'Enter', { permissions: 'fixture-next' })
  await settings(s, model, 'Enter', 'fixture-next')
  assert.ok(
    (await choice.inputValue()) === 'demo' && (await effort.inputValue()) === 'low' && (await speed(true)),
  )
  await choice.selectOption('limited')
  await profile.selectOption('fixture-other')
  await update('W20-196', 'Space', { permissions: 'fixture-other' })
  await settings(s, model, 'Enter', 'fixture-other')
  assert.ok((await choice.inputValue()) === 'demo' && (await speed(true)))
  await choice.selectOption('demo-next')
  assert.ok((await speed(false)) && (await fast.isDisabled()))
  await update('FE8.settings.custom', 'Enter', { model: 'demo-next', effort: 'medium' })
  await settings(s, model, 'Enter', 'fixture-other')
  assert.equal(await choice.inputValue(), 'demo-next')
  await choice.selectOption('demo')
  check(
    'W20-173',
    ids.size === 5 && (await speed(true)),
    '切到无匹配档位的模型，开关显示关闭，请求省略自定义档位，切回原模型后该档位仍可识别',
  )
  await activate(fast)
  assert.ok(await speed(false))
  await update('FE8.settings.clear', 'Enter', { model: 'demo', effort: 'low', serviceTier: null })
  await settings(s, model, 'Enter', 'fixture-other')
  check(
    'FE8.settings.reload',
    ids.size === 6 && (await speed(false)) && (await profile.inputValue()) === 'fixture-other',
    '初始档位非空时显式清空并确认 null，重新打开已关闭且选择的命名权限未丢失',
  )
  await activate(fast)
  assert.ok(await speed(true))
  await activate(fast)
  assert.ok(await speed(false))
  await effort.selectOption('medium')
  await update('W20-235', 'Enter', { model: 'demo', effort: 'medium' })
  await settings(s, model, 'Enter', 'fixture-other')
  check(
    'W20-174',
    ids.size === 7 &&
      (await speed(false)) &&
      (await effort.inputValue()) === 'medium' &&
      (await closeSettings(s, model, () => s.upper.press('Enter'))),
    '原始档位为空，临时开启再关闭后只提交模型和强度，不额外清空档位。重新打开与新强度一致',
  )
}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  await settings(s, s.model, 'Enter')
  if (mode === 'python') await changes()
  else {
    check(
      'FE8.Rust.settings.blocked',
      (await s.fast.isDisabled()) &&
        (await s.apply.isDisabled()) &&
        (await s.applyPolicy.isDisabled()) &&
        (await closeSettings(s, s.model, () => s.upper.press('Enter'))),
      'Rust 返回两个明确空占位，模型强度与权限不可选，快速档及应用不可用，未尝试写入',
    )
  }
  check(
    'FE8.settings.count',
    !expected &&
      ids.size === (mode === 'python' ? 7 : 0) &&
      s.writesOnly().length === ids.size &&
      !s.requests.includes(s.base + '/account'),
    '全程只允许指定设置和阅读记录，没有回合、指令、审批或账户查询',
  )
}
await pair(() => fixture(narrow, run, allow))
