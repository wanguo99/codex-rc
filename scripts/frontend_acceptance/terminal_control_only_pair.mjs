import { api, check, origin } from './registry_fixture.mjs'
import { probe, exact } from './terminal_probe.mjs'

const reports = []
let assets = 0
async function prepare(page) {
  page.on('request', (req) => {
    const url = new URL(req.url())
    if (
      url.origin === origin &&
      url.pathname.startsWith('/assets/SshTerminal-') &&
      url.pathname.endsWith('.js')
    )
      assets++
  })
  page.on('response', (r) => {
    if (r.url() === api + 'targets' && r.ok()) reports.push(r)
  })
}
async function run(ctx) {
  const { header, page, panel, activate } = ctx
  const targets = (await reports[0].json()).items
  const valid = targets.length === 1 && targets[0].id === ctx.target && targets[0].terminalRestricted === true
  await activate(header)
  await exact(page, '此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
  check(
    'W23-005',
    valid &&
      !assets &&
      ctx.streams.length === 0 &&
      !(await panel.count()) &&
      (await header.isEnabled()) &&
      ctx.events === 1,
    '临时 Python 注册表策略只收紧为控制专用，真实目标目录显式受限。点击后提示原因，不加载终端模块、握手或打开面板，工作台保持',
  )
}
await probe(run, prepare)
