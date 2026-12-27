import { test, assert, button, component, patch } from './harness.mjs'
import { phone } from './workbench.mjs'

const available = {
  managed: true,
  configurable: true,
  period: 'daily',
  channel: 'stable',
  strategy: 'notify',
  revision: null,
  state: 'idle',
  checkedAt: 1700000000,
  latest: '0.1.0',
  installable: true,
  source: 'github',
}

// A ref-backed status feed lets the real policy editor see concurrent revisions,
// role-dependent controls and legacy responses independently of the polling tests.
async function editor(t, initial = available, options = {}, file = 'UpdatePolicy.vue') {
  const p = await component(t, options)
  await p.evaluate(
    async ([status, file]) => {
      const { markRaw, ref } = window.Vue
      window.historyOfActions = []
      const updates = markRaw({
        status: ref(status),
        active: ref(false),
        error: ref(''),
        installing: ref(false),
        outcome: ref(''),
        checkMessage: ref(''),
        progressOpen: ref(true),
        pending: ref(null),
        reconnecting: ref(false),
        async refresh(action, settings) {
          window.historyOfActions.push([action, settings])
          if (window.failSave) {
            this.error.value = '模拟版本冲突'
            return
          }
          if (action === 'configure') {
            const { period, channel, strategy } = settings
            this.status.value = { ...this.status.value, period, channel, strategy, revision: 'saved' }
            return true
          }
        },
      })
      await window.mount(file, { updates, restarting: false })
    },
    [initial, file],
  )
  const change = async (fields = {}, props = {}) =>
    p.evaluate(
      ([fields, props]) => {
        const u = window.props.updates
        u.status.value = { ...u.status.value, ...fields }
        for (const [k, v] of Object.entries(props)) u[k].value = v
      },
      [fields, props],
    )
  return {
    p,
    change,
    period: p.getByLabel('版本检测周期'),
    channel: p.getByLabel('更新通道'),
    strategy: p.getByLabel('升级操作'),
    confirm: p.getByRole('checkbox', { name: /允许服务器/ }),
    start: button(p, '开始更新'),
    save: button(p, '保存更新策略'),
    check: button(p, '立即检查'),
    history: () => p.evaluate(() => window.historyOfActions),
  }
}
const autoOption = (strategy) => strategy.locator('option[value=auto]')

test('检测周期、通道、三种操作与确认框逐项切换，关闭检测撤回自动授权草稿', async (t) => {
  const { p, period, strategy, channel, confirm, save, check, start, history } = await editor(t)
  // CHECK update-panel-periods
  assert.deepEqual(await period.locator('option').allTextContents(), [
    '每天',
    '每周',
    '每月（30 天）',
    '关闭检测',
  ])
  await period.selectOption('weekly')
  // CHECK update-panel-weekly
  assert.equal(await period.inputValue(), 'weekly')
  await period.selectOption('monthly')
  // CHECK update-panel-monthly
  assert.equal(await period.inputValue(), 'monthly')
  await period.selectOption('daily')
  // CHECK update-panel-daily
  assert.equal(await period.inputValue(), 'daily')
  await strategy.selectOption('ignore')
  // CHECK update-panel-ignore
  await p.getByText('仍按周期检查，隐藏版本红点。').waitFor()
  await strategy.selectOption('notify')
  // CHECK update-panel-notify
  await p.getByText(/由管理员决定何时升级/).waitFor()
  await strategy.selectOption('auto')
  // CHECK update-panel-auto
  assert.ok(await save.isDisabled())
  assert.ok(await confirm.isVisible())
  await confirm.check()
  // CHECK update-panel-allow
  assert.ok(await save.isEnabled())
  await confirm.uncheck()
  // CHECK update-panel-deny
  assert.ok(await save.isDisabled())
  await confirm.check()
  await channel.selectOption('preview')
  // CHECK update-panel-channel-preview
  assert.equal(await channel.inputValue(), 'preview')
  assert.equal(await confirm.isChecked(), false)
  assert.ok(await check.isDisabled())
  assert.equal(await start.count(), 0)
  await p.getByText(/请先保存更新通道/).waitFor()
  await channel.selectOption('stable')
  // CHECK update-panel-channel-stable
  assert.ok(await check.isEnabled())
  assert.ok(await start.isVisible())
  await confirm.check()
  await period.selectOption('weekly')
  // CHECK update-panel-unconfirm
  assert.equal(await confirm.isChecked(), false)
  await confirm.check()
  await period.selectOption('off')
  // CHECK update-panel-off
  assert.equal(await strategy.inputValue(), 'notify')
  assert.ok(await autoOption(strategy).isDisabled())
  assert.equal(await confirm.count(), 0)
  assert.ok(await check.isEnabled())
  await p.getByText(/仍可手动检查/).waitFor()
  assert.deepEqual(await history(), [])
})

test('策略草稿只在明确保存后采用新修订号，下一次更改清除已保存状态', async (t) => {
  const { p, period, strategy, channel, confirm, save, history } = await editor(t)
  await period.selectOption('monthly')
  await channel.selectOption('preview')
  await strategy.selectOption('auto')
  await confirm.check()
  await save.click()
  // CHECK update-panel-configure
  assert.deepEqual(await history(), [
    [
      'configure',
      { revision: null, strategy: 'auto', channel: 'preview', period: 'monthly', confirmAutomatic: true },
    ],
  ])
  await p.getByText('更新策略已保存').waitFor()
  // CHECK update-panel-saved
  assert.equal(await confirm.isChecked(), false)
  assert.ok(await save.isDisabled())
  await strategy.selectOption('notify')
  // CHECK update-panel-edited
  assert.equal(await p.getByText('更新策略已保存').count(), 0)
  await save.click()
  assert.equal((await history())[1][1].revision, 'saved')
})

test('跨管理员修订冲突冻结旧表单，从最新快照重读而不额外提交', async (t) => {
  const { p, change, period, channel, strategy, save, confirm, history } = await editor(t)
  await strategy.selectOption('auto')
  await confirm.check()
  await change({ period: 'weekly', channel: 'preview', revision: 'changed' })
  const reload = button(p, '设置已变更，重新读取')
  // CHECK update-panel-stale
  await reload.waitFor()
  assert.ok(await period.isDisabled())
  assert.equal(await save.count(), 0)
  assert.equal(await strategy.inputValue(), 'auto')
  assert.equal(await period.inputValue(), 'daily')
  await reload.click()
  // CHECK update-panel-reload
  assert.equal(await strategy.inputValue(), 'notify')
  assert.equal(await period.inputValue(), 'weekly')
  assert.equal(await channel.inputValue(), 'preview')
  assert.ok(await save.isEnabled())
  assert.deepEqual(await history(), [])
  await p.evaluate(() => (window.failSave = true))
  await save.click()
  // CHECK update-panel-save-fail
  assert.equal(await p.getByRole('alert').innerText(), '模拟版本冲突')
  assert.equal(await p.getByText('更新策略已保存').count(), 0)
  assert.equal((await history())[0][1].revision, 'changed')
})

test('加载、检查、忙碌、未检查、旧组件、普通安装和缺少候选签名', async (t) => {
  const { p, change, period, strategy, save, start, check } = await editor(t, null)
  // CHECK update-panel-loading
  await p.getByText('正在读取更新策略…').waitFor()
  assert.equal(await save.count(), 0)
  await change({ ...available, checkedAt: null, latest: null })
  // CHECK update-panel-never
  await p.getByText('尚未检查').waitFor()
  await change({ checkedAt: 1700000000 })
  // CHECK update-panel-policy-current
  await p.getByText(/已是最新版本.*上次检查/).waitFor()
  await change({ latest: '0.1.0', error: '模拟更新异常' })
  // CHECK update-panel-status-error
  await p.getByText('模拟更新异常').waitFor()
  assert.equal(await start.count(), 0)
  await change({ error: null, configurable: false })
  // CHECK update-panel-policy-old
  await p.getByText('请由服务所有者更新托管升级组件。').waitFor()
  assert.equal(await period.count(), 0)
  assert.equal(await save.count(), 0)
  await change({ configurable: true, managed: false })
  // CHECK update-panel-portable
  await p.getByText('服务器尚未启用托管升级。').waitFor()
  assert.ok(await autoOption(strategy).isDisabled())
  assert.ok(await check.isEnabled())
  assert.equal(await start.count(), 0)
  await change({ managed: true, localAvailable: true, installable: false })
  // CHECK update-panel-unsigned
  await p.getByText('暂无匹配当前构建的签名更新包。').waitFor()
  assert.equal(await start.count(), 0)
  // CHECK update-panel-local-notice
  await p.getByText(/自动检查 GitHub 和本地签名包.*整台服务器/).waitFor()
  await change({ installable: true }, { active: true })
  // CHECK update-panel-busy
  assert.ok(await start.isDisabled())
  assert.ok(await save.isDisabled())
  assert.ok(await check.isDisabled())
  assert.ok(await period.isDisabled())
  await change({}, { checkMessage: '正在检查更新…' })
  // CHECK update-panel-check-message
  await p.getByText('正在检查更新…').waitFor()
  assert.equal(await start.count(), 0)
  await change({}, { active: false, checkMessage: '', error: '操作失败' })
  // CHECK update-panel-action-error
  assert.equal(await p.getByRole('alert').innerText(), '操作失败')
  assert.equal(await start.count(), 0)
})

test('手机更新表单保证触控尺寸，通道草稿与后台安装并存时仍能重开浮窗', async (t) => {
  const { p, change, period, save, channel } = await editor(t, available, phone)
  // CHECK update-panel-touch
  assert.ok((await period.boundingBox()).height >= 44)
  assert.ok((await save.boundingBox()).height >= 44)
  await channel.selectOption('preview')
  await change({}, { active: true, installing: true, progressOpen: false })
  const progress = button(p, '更新中')
  await progress.tap()
  // CHECK update-panel-reopen-channel
  assert.ok(await p.evaluate(() => window.props.updates.progressOpen.value))
})

test('浮窗依次覆盖提交、排队、下载、校验、安装、重启和终态优先级', async (t) => {
  const { p, change } = await editor(t, available, phone, 'workspace/UpdateProgress.vue')
  const message = () => p.getByRole('status').innerText()
  // CHECK update-panel-default
  assert.equal(await message(), '正在核对更新状态…')
  await change({ installPhase: 'queued' })
  // CHECK update-panel-queued
  assert.equal(await message(), '正在准备更新…')
  await change({ installPhase: 'downloading', source: 'local' })
  // CHECK update-panel-read-local
  assert.equal(await message(), '正在读取本地更新包')
  await change({ source: 'github' })
  // CHECK update-panel-download
  assert.equal(await message(), '正在下载更新包')
  await change({ installPhase: 'verifying' })
  // CHECK update-panel-verify
  assert.equal(await message(), '正在校验更新包')
  await change({ installPhase: 'installing', state: 'switching' })
  // CHECK update-panel-install
  assert.equal(await message(), '正在备份并安装更新')
  await change({ installPhase: null })
  // CHECK update-panel-switching
  assert.equal(await message(), '正在安装并重启服务')
  await change({}, { reconnecting: true })
  // CHECK update-panel-recover
  assert.equal(await message(), '正在重新连接，核对更新进度…')
  await change({ installPhase: 'restarting' })
  // CHECK update-panel-restart
  assert.equal(await message(), '正在重启服务，等待连接…')
  await change({ installPhase: 'verifying' })
  await patch(p, { restarting: true })
  assert.equal(await message(), '正在重启服务，等待连接…')
  await change({}, { pending: 'install' })
  // CHECK update-panel-submit
  assert.equal(await message(), '正在提交更新…')
  await change({}, { outcome: '升级成功' })
  // CHECK update-panel-outcome
  assert.equal(await message(), '升级成功')
  assert.equal(await p.locator('progress').count(), 0)
  await button(p, '收起更新进度').tap()
  // CHECK update-panel-tap
  assert.equal(await p.evaluate(() => window.props.updates.progressOpen.value), false)
})

test('下载字节边界、百分比向下取整、遮挡与移动端窄屏', async (t) => {
  const { p, change } = await editor(
    t,
    { ...available, state: 'downloading' },
    phone,
    'workspace/UpdateProgress.vue',
  )
  const bar = p.getByRole('progressbar', { name: '更新进度' })
  for (const [downloadedBytes, totalBytes] of [
    [null, 100],
    [5, null],
    [0, 0],
    [-1, 10],
    [11, 10],
  ]) {
    await change({ downloadedBytes, totalBytes })
    // CHECK update-panel-unknown-size
    assert.equal(await bar.getAttribute('value'), null)
    assert.equal(await p.locator('small').count(), 0)
  }
  for (const [downloadedBytes, value] of [
    [0, 0],
    [1000000, 33],
    [3000000, 100],
  ]) {
    await change({ downloadedBytes, totalBytes: 3000000 })
    // CHECK update-panel-percent
    assert.equal(await bar.getAttribute('value'), String(value))
    assert.equal(
      await p.locator('small').innerText(),
      (downloadedBytes / 1e6).toFixed(1) + ' / 3.0 MB · ' + value + '%',
    )
  }
  await change({ state: 'verifying' })
  assert.equal(await bar.getAttribute('value'), null)
  await p.setViewportSize({ width: 320, height: 660 })
  // CHECK update-panel-overlay
  assert.ok(
    await p.locator('.update-float').evaluate((el) => {
      const b = el.getBoundingClientRect()
      return (
        b.left >= 0 &&
        b.right <= innerWidth &&
        getComputedStyle(el).pointerEvents === 'none' &&
        getComputedStyle(el.querySelector('button')).pointerEvents === 'auto'
      )
    }),
  )
})
