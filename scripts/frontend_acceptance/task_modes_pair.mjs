import { button, field, narrow, check, api } from './registry_fixture.mjs'
import { task, python, scope, allow, ids, reads } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  const { path, base, id, target, epoch } = scope
  const input = field(page, '会话消息输入')
  const draft = '合成模式草稿'
  await input.fill(draft)
  const box = page.locator('.composer-status').getByRole('checkbox', { name: 'Plan 模式' })
  const label = page.locator('.composer-status .plan-mode')
  const notice = button(page, '关闭模式提示')
  const fresh = path + '/control'
  const settings = path + '/settings'
  const collaboration = path + '/collaboration?epoch=' + encodeURIComponent(epoch)
  await box.waitFor()
  if (!python) {
    check(
      'FE8.Rust.mode',
      (await box.isDisabled()) && !ids.length && (await input.inputValue()) === draft,
      'Rust 未提供可用模式修订，输入区模式开关不可用，无设置请求',
    )
    return
  }
  await page.waitForFunction(
    () => !document.querySelector('.composer-status input[aria-label="Plan 模式"]')?.disabled,
  )
  async function change(method, mode, tag, blocked = false) {
    const offset = reads.length
    const count = ids.length
    let revision, before
    allow(settings, (fields) => {
      before = reads.length
      revision = fields.expectedModeRevision
      return {
        collaborationMode: mode,
        expectedModeRevision: /^[a-f0-9]{32}$/.test(revision) ? revision : null,
      }
    })
    const [result, capability] = await Promise.all([
      page.waitForResponse(settings),
      page.waitForResponse(collaboration),
      method(),
    ])
    const operation = await result.json()
    const supported = await capability.json()
    const checkUrl = base + '/operations?threadId=' + encodeURIComponent(id)
    const prior = reads.slice(offset, before)
    const control = await prior.find((r) => r.url() === fresh).json()
    const list = await prior.find((r) => r.url() === api + 'targets').json()
    const operations = await prior.find((r) => r.url() === checkUrl).json()
    check(
      'W19-331',
      control.targetId === target &&
        control.epoch === epoch &&
        control.thread.id === id &&
        control.thread.modeRevision === revision &&
        control.thread.status === 'idle' &&
        control.thread.collaborationMode !== mode &&
        !control.thread.pendingCount &&
        !control.thread.activeTurnId &&
        list.items.some((t) => t.id === target && t.manageable && t.connectionState === 'online') &&
        operations.items.every((op) => op.targetId === target && op.threadId === id),
      '模式提交前核对本会话控制、近期操作和可管理在线目标，模式修订与请求绑定',
    )
    check(
      'W19-332',
      capability.ok() &&
        supported.supported &&
        supported.mode === control.thread.collaborationMode &&
        supported.revision === revision &&
        supported.threadId === id &&
        supported.targetId === target &&
        supported.epoch === epoch,
      '读取协作能力和旧模式修订，真实后台核对默认与 Plan 掩码',
    )
    const ok =
      result.ok() &&
      operation.threadId === id &&
      operation.targetId === target &&
      operation.action === 'settings' &&
      operation.operationId === ids.at(-1) &&
      ids.length === count + 1
    if (blocked) {
      await page
        .getByText(/未切换模式，请核对是否有活跃目标或待处理的交互/)
        .first()
        .waitFor()
      check(
        tag,
        ok &&
          operation.state === 'rejected' &&
          !(await box.isChecked()) &&
          (await input.inputValue()) === draft,
        '首次切换被实际服务拒绝，原生端仍有激活目标，显示核对提示且没有自动重试',
      )
      return
    }
    await page.waitForFunction((checked) => {
      const el = document.querySelector('.composer-status input[aria-label="Plan 模式"]')
      return el && !el.disabled && el.checked === checked
    }, mode === 'plan')
    check(
      tag,
      ok && operation.state === 'confirmed' && (await input.inputValue()) === draft,
      '当前输入手势触发一次 ' + mode + ' 设置操作，核实独立确认和回读勾选状态，原聊天草稿不变',
    )
    check(
      'W19-333',
      operation.action === 'settings' &&
        !('model' in result.request().postDataJSON()) &&
        !('effort' in result.request().postDataJSON()),
      '浏览器仅切换协作模式，原生调用另检验模型和推理设置不变',
    )
  }
  await change(() => activate(box), 'plan', 'W19-334', true)
  await change(() => activate(box), 'plan', narrow ? 'W19-320' : 'W19-318')
  await notice.waitFor()
  check(
    'W19-327',
    await page.getByText(/这条会话的其他客户端也会切到 Plan/).isVisible(),
    '首次成功进入计划模式提示同一会话其他客户端也会看到该模式',
  )
  if (!narrow) {
    await activate(notice)
    check(
      'W19-328',
      !(await notice.count()) && (await box.isChecked()) && ids.length === 2,
      '关闭提醒不回退模式，也不写入设置',
    )
  }
  await change(() => activate(box), 'default', narrow ? 'W19-324' : 'W19-322')
  if (narrow) check('W19-329', !(await notice.count()), '离开计划模式清除首次提示')
  await change(() => activate(label), 'plan', narrow ? 'W19-677' : 'W19-319')
  check('W19-327.once', !(await notice.count()), '再次进入计划不重复介绍')
  await change(() => activate(label), 'default', narrow ? 'W19-678' : 'W19-323')
  if (!narrow) {
    await change(() => box.press('Space'), 'plan', 'W19-321')
    await change(() => box.press('Space'), 'default', 'W19-325')
  }
})
