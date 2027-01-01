import { mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit, closeSettings } from './status_controls_pair.mjs'

const s = {}
async function run(page, writes, activate) {
  await attach(s, page, writes, activate)
  const { path, settings, choice, profile, effort, apply, applyPolicy, fast, model, upper } = s
  const [m, p] = await Promise.all([
    page.waitForResponse(path + '/models'),
    page.waitForResponse(path + '/permission-profiles'),
    activate(model),
  ])
  await settings.waitFor()
  await settings.getByText('读取原生配置…', { exact: true }).waitFor({ state: 'detached' })
  const errors = await settings.locator('p.error').allTextContents()
  const [models, permissions] = await Promise.all([m.json(), p.json()])
  const disabled = await Promise.all(
    [choice, profile, effort, apply, applyPolicy, fast].map((el) => el.isDisabled()),
  )
  const response =
    mode === 'rust'
      ? [m, p].every((r) => r.ok() && r.headers()['x-rc-stub'] === 'true') &&
        !models.items.length &&
        !permissions.items.length
      : m.status() === 409 &&
        p.status() === 409 &&
        models.detail === '模型目录分页异常。' &&
        permissions.detail === '权限模式目录分页异常。' &&
        [models, permissions].every((r, i) => errors[i] === r.detail + '（请求 ID：' + r.requestId + '）')
  check(
    'W20-135.both',
    response &&
      m.request().method() === 'GET' &&
      p.request().method() === 'GET' &&
      errors.length === 2 &&
      disabled.every(Boolean) &&
      !s.writesOnly().length &&
      (await closeSettings(s, model, () => activate(upper))),
    mode === 'rust'
      ? '两份占位均提示不可用，选择、Fast 和提交全部禁用，可关闭且无写入'
      : '两份原生目录分别返回重复游标，各自显示 409 对应的错误及请求号，禁用选择和提交，可关闭且无写入',
  )
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
