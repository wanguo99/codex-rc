// The archived loop asserts first. Record only the exact case ID and this check's line.
import assert from 'node:assert/strict'
import { appendFileSync } from 'node:fs'
import { getCallSites } from 'node:util'

function check(id, actual, expected) {
  assert.match(id, /^W\d{2}-\d{3}$/)
  assert.deepStrictEqual(actual, expected, id)
  const line = getCallSites(2)[1].lineNumber
  appendFileSync(new URL('../cases.jsonl', import.meta.url), JSON.stringify({ id, line }) + '\n')
}

async function layout(ctx, pending) {
  const p = ctx.page
  assert.equal(await p.locator('.workspace.chat-fullscreen').count(), 0)
  if (pending) assert.equal(await p.locator('.interaction-window-stack').isVisible(), true)
  assert.deepEqual(
    [ctx.interactionWrites, ctx.windowWrites, ctx.commandWrites, ctx.lifecycleWrites],
    [[], [], [], []],
  )
}

export async function propagation(ctx, mode, result) {
  await layout(ctx, false)
  const modes = {
    不冒泡: ['W07-400', ['消息'], false, true],
    阻止传播: ['W07-401', ['消息', '外层'], false, true],
    取消默认: ['W07-402', ['消息', '外层', '工作台'], true, true],
    非元素: ['W07-403', ['消息', '外层', '工作台'], false, true],
    已移出消息区: ['W07-404', ['消息', '外层', '工作台'], false, false],
  }
  const [id, ...expected] = modes[mode]
  check(id, [result, await ctx.input.inputValue()], [expected, '切换前的草稿'])
}

export async function outer(ctx, selector) {
  const id = { '.sessions': 'W07-407', '.transcript-wrap': 'W07-409' }[selector]
  if (!id) return
  await layout(ctx, true)
  check(id, await ctx.page.locator('.workspace ' + selector).isVisible(), true)
}

export async function selection(ctx, where, before) {
  const [id, value] = {
    正文: ['W07-410', '项目 A 最近消息'],
    标题: ['W07-411', '项目 A'],
    无法读取: ['W07-412', null],
  }[where]
  await layout(ctx, true)
  check(id, before, value)
}

export async function control(ctx, sample, reached) {
  const id = {
    button: 'W07-413',
    a: 'W07-414',
    input: 'W07-415',
    textarea: 'W07-416',
    select: 'W07-417',
    label: 'W07-418',
    summary: 'W07-419',
    contenteditable: 'W07-420',
    'role=button': 'W07-421',
    'role=switch': 'W07-422',
    'role=link': 'W07-423',
    'tabindex=0': 'W07-424',
    'tabindex=-1': 'W07-425',
  }[sample]
  await layout(ctx, true)
  check(id, reached, [true, false])
}

export function install(path, calls, stored) {
  if (path !== '/central/') return
  check(
    'W24-351',
    [calls.slice(0, 2), calls.at(-1), [...stored.keys()]],
    [
      [
        ['fetch', path, 'no-store'],
        ['put', path],
      ],
      'skip',
      [path],
    ],
  )
}

export async function navigate(path, suffix, calls, stored) {
  if (path !== '/central/') return
  const id = { '': 'W24-370', 'login?register=1': 'W24-371' }[suffix]
  const copy = await stored.get(path).clone().text()
  assert.match(copy, /data-codex-startup/)
  check(
    id,
    [calls.slice(-2), [...stored.keys()]],
    [
      [
        ['fetch', path + suffix, undefined],
        ['put', path],
      ],
      [path],
    ],
  )
}

export function reuse(path, calls, ticket) {
  const id = { '/central/': 'W24-427', '/central/login': 'W24-428' }[path]
  if (!id) return
  check(id, calls.slice(3), [
    ['focus', path + '?entry=1'],
    ['message', { type: 'rc-open-notice', ticket }],
  ])
}

export function launch(origin, calls, ticket, sample) {
  const opens = calls.filter(([method]) => method === 'open')
  check('W24-436', opens, [['open', origin + '/' + (ticket === sample ? '#notice=' + sample : '')]])
}

export async function tutorial(page, name, label, trigger, card, traffic) {
  const expected = {
    'FRP/外部 HTTPS 验证': ['W24-548', 'curl --fail https://rc.example.com:16202/api/v2/health/ready'],
    'Tailscale/验证本地 HTTPS': ['W24-559', 'curl --fail https://127.0.0.1:6202/api/v2/health/ready'],
    'Tailscale/检查网络及外部 HTTPS（替换域名）': [
      'W24-562',
      'tailscale status\ntailscale serve status\ncurl --fail https://rc-node.example.ts.net/api/v2/health/ready',
    ],
  }[name + '/' + label]
  const id = {
    'Linux 平台/Ubuntu / Debian': 'W24-494',
    'Linux 平台/Fedora / RHEL 系': 'W24-495',
    'Linux 平台/查看设备 IP 和登录用户': 'W24-496',
    'Linux 平台/生成专用 SSH 密钥': 'W24-497',
    'Linux 平台/授权公钥（示例）': 'W24-498',
    'Linux 平台/SSH 连接检查': 'W24-499',
    'Linux 平台/专用密钥连接检查（私钥所在终端）': 'W24-500',
    'Linux 平台/安装示例（已有 npm）': 'W24-501',
    'Linux 平台/查询 CLI 和后台版本': 'W24-502',
    'Linux 平台/启动共享后台': 'W24-503',
    'Linux 平台/检查控制 Socket': 'W24-504',
    'Linux 平台/共享后台新会话': 'W24-505',
    'Linux 平台/共享后台恢复会话（替换 ID）': 'W24-506',
    'Linux 平台/Linux 主机公钥': 'W24-507',
    'Windows 平台/管理员 PowerShell': 'W24-516',
    'Windows 平台/检查 Windows 防火墙': 'W24-517',
    'Windows 平台/查看设备 IP 和登录用户': 'W24-518',
    'Windows 平台/生成专用 SSH 密钥': 'W24-519',
    'Windows 平台/SSH 连接检查': 'W24-520',
    'Windows 平台/专用密钥连接检查（私钥所在终端）': 'W24-521',
    'Windows 平台/安装示例（已有 npm）': 'W24-522',
    'Windows 平台/查询 CLI 和后台版本': 'W24-523',
    'Windows 平台/启动共享后台': 'W24-524',
    'Windows 平台/Windows SSH 后台检查': 'W24-525',
    'Windows 平台/共享后台新会话': 'W24-526',
    'Windows 平台/共享后台恢复会话（替换 ID）': 'W24-527',
    'Windows 平台/Windows 主机公钥': 'W24-528',
    'FRP/查看架构与解压（替换文件名及目录）': 'W24-537',
    'FRP/公网服务器安装 frps': 'W24-538',
    'FRP/Codex RC 主机安装 frpc': 'W24-539',
    'FRP/生成随机 FRP Token': 'W24-540',
    'FRP/frps.toml': 'W24-541',
    'FRP/校验并启动 frps': 'W24-542',
    'FRP/Codex RC HTTPS 配置片段': 'W24-543',
    'FRP/frpc.toml': 'W24-544',
    'FRP/校验并启动 frpc': 'W24-545',
    'FRP/systemd 用户服务': 'W24-546',
    'FRP/启用与检查用户服务': 'W24-547',
    'FRP/外部 HTTPS 验证': 'W24-548',
    'Tailscale/Linux 安装': 'W24-556',
    'Tailscale/登录并查看网络状态': 'W24-557',
    'Tailscale/Debian / Ubuntu 安装已核验的本地 CA（可选）': 'W24-558',
    'Tailscale/验证本地 HTTPS': 'W24-559',
    'Tailscale/启动私有 HTTPS 代理': 'W24-560',
    'Tailscale/Codex RC HTTPS 配置片段': 'W24-561',
    'Tailscale/检查网络及外部 HTTPS（替换域名）': 'W24-562',
  }[name + '/' + label]
  const command = await card.locator('code').textContent()
  assert.ok(command.length)
  if (expected) assert.deepEqual([id, command], expected)
  const before = await page.evaluate(() => {
    const clipboard = navigator.clipboard
    window.restoreCopy = [clipboard.writeText, document.execCommand]
    clipboard.writeText = async () => {
      throw new Error('denied')
    }
    document.execCommand = () => false
    return [window.copied.length, window.copied.at(-1)]
  })
  try {
    await trigger.click()
    const status = card.getByRole('status')
    await status.waitFor({ timeout: 5000 })
    const copied = await page.evaluate(() => window.copied.length)
    check(
      id,
      [before[1], copied, await status.innerText(), await card.locator('code').textContent(), traffic],
      [command, before[0], '复制失败，请手动选择文字', command, []],
    )
  } finally {
    await page.evaluate(() => {
      const [writeText, execCommand] = window.restoreCopy
      navigator.clipboard.writeText = writeText
      document.execCommand = execCommand
      delete window.restoreCopy
    })
  }
}

export function item(ctx, method, action, label, added, actual, expected) {
  const [name, clickAdd, clickRemove, tapAdd, tapRemove, enterAdd, spaceAdd, enterRemove, spaceRemove] = {
    pin: ['置顶会话', 'W07-173', 'W07-174', 'W07-197', 'W07-198', 'W07-324', 'W07-325', 'W07-326', 'W07-327'],
    rename: [
      '重命名',
      'W07-175',
      'W07-176',
      'W07-199',
      'W07-200',
      'W07-328',
      'W07-329',
      'W07-330',
      'W07-331',
    ],
    mute: [
      '会话勿扰',
      'W07-177',
      'W07-178',
      'W07-201',
      'W07-202',
      'W07-332',
      'W07-333',
      'W07-334',
      'W07-335',
    ],
    copyId: [
      '复制会话 ID',
      'W07-179',
      'W07-180',
      'W07-203',
      'W07-204',
      'W07-336',
      'W07-337',
      'W07-338',
      'W07-339',
    ],
    search: [
      '查找消息',
      'W07-181',
      'W07-182',
      'W07-205',
      'W07-206',
      'W07-340',
      'W07-341',
      'W07-342',
      'W07-343',
    ],
    details: [
      '会话详情',
      'W07-183',
      'W07-184',
      'W07-207',
      'W07-208',
      'W07-344',
      'W07-345',
      'W07-346',
      'W07-347',
    ],
    plan: [
      '工作计划',
      'W07-185',
      'W07-186',
      'W07-209',
      'W07-210',
      'W07-348',
      'W07-349',
      'W07-350',
      'W07-351',
    ],
    goal: [
      '任务目标',
      'W07-187',
      'W07-188',
      'W07-211',
      'W07-212',
      'W07-352',
      'W07-353',
      'W07-354',
      'W07-355',
    ],
    children: [
      '子智能体',
      'W07-189',
      'W07-190',
      'W07-213',
      'W07-214',
      'W07-356',
      'W07-357',
      'W07-358',
      'W07-359',
    ],
    copyResume: [
      '复制终端恢复命令',
      'W07-191',
      'W07-192',
      'W07-215',
      'W07-216',
      'W07-360',
      'W07-361',
      'W07-362',
      'W07-363',
    ],
    unarchive: [
      '恢复归档',
      'W07-193',
      'W07-194',
      'W07-217',
      'W07-218',
      'W07-364',
      'W07-365',
      'W07-366',
      'W07-367',
    ],
    delete: [
      '永久删除',
      'W07-195',
      'W07-196',
      'W07-219',
      'W07-220',
      'W07-368',
      'W07-369',
      'W07-370',
      'W07-371',
    ],
  }[action]
  const [add, remove] = {
    click: [clickAdd, clickRemove],
    tap: [tapAdd, tapRemove],
    Enter: [enterAdd, enterRemove],
    Space: [spaceAdd, spaceRemove],
  }[method]
  assert.equal(name, label)
  assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
  check(added ? add : remove, [actual, actual.filter((k) => k === action).length], [expected, added ? 1 : 0])
}

export function edit(ctx, common, method, action, personal, writes) {
  // The original check above each call asserts the exact order and focus.
  const group = common
    ? {
        open: ['W07-298', 'W07-299'],
        up: ['W07-312', 'W07-313', 'W07-379'],
        down: ['W07-314', 'W07-315', 'W07-380'],
        defaults: ['W07-316', 'W07-317', 'W07-381'],
        cancel: ['W07-318', 'W07-319', 'W07-382'],
        close: ['W07-320', 'W07-321', 'W07-383'],
        save: ['W07-322', 'W07-323', 'W07-384'],
      }
    : {
        open: ['W07-296', 'W07-297'],
        up: ['W07-300', 'W07-301', 'W07-372'],
        down: ['W07-302', 'W07-303', 'W07-373'],
        defaults: ['W07-304', 'W07-305', 'W07-374'],
        cancel: ['W07-306', 'W07-307', 'W07-375'],
        close: ['W07-308', 'W07-309', 'W07-376'],
        save: ['W07-310', 'W07-311', 'W07-377'],
      }
  if (method === 'tap' && action === 'open') return
  const id = group[action][['Enter', 'Space', 'tap'].indexOf(method)]
  const saved = Number(action === 'save')
  check(
    id,
    [personal.revision, writes.length, ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites],
    [4 + saved, saved, [], [], []],
  )
}

export function field(label, action, order, position, delta) {
  if (delta === 0) return
  const id = {
    模型: ['W24-061', 'W24-070', 'W24-079', 'W24-088'],
    推理强度: ['W24-062', 'W24-071', 'W24-080', 'W24-089'],
    'Git 分支': ['W24-063', 'W24-072', 'W24-081', 'W24-090'],
    上下文: ['W24-064', 'W24-073', 'W24-082', 'W24-091'],
    账户额度: ['W24-065', 'W24-074', 'W24-083', 'W24-092'],
    连接状态: ['W24-066', 'W24-075', 'W24-084', 'W24-093'],
    权限: ['W24-067', 'W24-076', 'W24-085', 'W24-094'],
    重置时间: ['W24-068', 'W24-077', 'W24-086', 'W24-095'],
    重置倒计时: ['W24-069', 'W24-078', 'W24-087', 'W24-096'],
  }[label][['hide', 'show', 'up', 'down'].indexOf(action)]
  const expected = action === 'hide' ? -1 : action === 'show' ? order.length - 1 : position + delta
  check(id, [order.indexOf(label), new Set(order).size], [expected, order.length])
}

export function preference(personal, key, label, on, actual) {
  const id = {
    follow: ['W24-294', 'W24-295', 'W24-296', 'W24-297', 'W24-298', 'W24-299', 'W24-300', 'W24-301'],
    待审批: ['W24-302', 'W24-303', 'W24-304', 'W24-305', 'W24-306', 'W24-307', 'W24-308', 'W24-309'],
    待回答: ['W24-310', 'W24-311', 'W24-312', 'W24-313', 'W24-314', 'W24-315', 'W24-316', 'W24-317'],
    任务完成: ['W24-318', 'W24-319', 'W24-320', 'W24-321', 'W24-322', 'W24-323', 'W24-324', 'W24-325'],
    执行异常: ['W24-326', 'W24-327', 'W24-328', 'W24-329', 'W24-330', 'W24-331', 'W24-332', 'W24-333'],
  }[label][['click', 'label', 'tap', 'Space'].indexOf(key) + (on ? 0 : 4)]
  check(id, [actual, personal.settings, personal.revision], [on, null, 0])
}
