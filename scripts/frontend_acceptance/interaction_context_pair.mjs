// Only the parent can supply these display events. This probe never arms an answer.
import assert from 'node:assert/strict'
import { button, check, mode, narrow, pair } from './registry_fixture.mjs'
import { client, ids, one, latest, open, cleared, peersAgree, stage } from './interaction_pair.mjs'

const seen = new Set()
const clean = (a, b) =>
  ids.size === 0 &&
  [a, b].every((peer) => !peer.outgoing.length && !peer.writes.some((url) => url.endsWith('/responses')))
const focused = (locator) => locator.evaluate((el) => document.activeElement === el)
const main = (peer) => peer.dock.locator('.interaction-banner-main')
const preview = (peer) => peer.dock.locator('.interaction-banner-context')
const header = (peer) => peer.dock.locator('.dialog-header h2')
const card = (peer) => peer.dock.locator('.request-card')
const summary = (peer) => card(peer).locator('.request-approval-details summary')
const body = (peer) => card(peer).locator('.request-full-body')
const code = (peer, label) => body(peer).locator('pre[aria-label="' + label + '完整内容"]')
const tone = async (peer, value) => {
  const badge = peer.dock.locator('.interaction-tone-label')
  return (
    (await peer.page.locator('.interaction-dock-host').getAttribute('data-tone')) === value &&
    (value === 'ordinary'
      ? !(await badge.count())
      : (await badge.isVisible()) && (await badge.innerText()) === (value === 'danger' ? '高风险' : '权限'))
  )
}
function display(a, b, id, verify) {
  return displayContext(false, a, b, id, verify)
}
async function displayContext(legacy, a, b, id, verify) {
  await stage(id)
  const requests = await Promise.all(
    [a, b].map(async (peer) => {
      const view = await latest(peer, (r) => !seen.has(r.key))
      assert.equal(view.epoch, peer.epoch)
      await main(peer).waitFor()
      await peer.dot.waitFor({ state: 'attached' })
      return one(view.pending)
    }),
  )
  if (!legacy && ['unknown', 'file-missing', 'oversize'].includes(id)) {
    const [left, right] = requests
    assert.ok(
      left.key &&
        left.key === right.key &&
        left.method === right.method &&
        requests.every((r) => r.contextIncomplete && !r.contextVersion),
    )
  } else assert.ok(peersAgree(...requests))
  seen.add(requests[1].key)
  await verify(requests[1], requests[0])
  assert.ok(clean(a, b))
  await stage('cancel')
  await cleared(a, b)
}
const activate = (peer, el, key) => (key ? el.press(key) : peer.activate(el))
async function details(peer, key) {
  await activate(peer, button(peer.dock, '查看详情'), key)
  await body(peer).waitFor()
  return (await summary(peer).innerText()) === '收起详情' && (await focused(summary(peer)))
}
async function toggle(peer, key) {
  const el = summary(peer)
  const closed = !(await body(peer).count())
  await activate(peer, el, key)
  await body(peer).waitFor({ state: closed ? 'visible' : 'detached' })
  return (
    (await el.innerText()) === (closed ? '收起详情' : '查看详情') &&
    (await card(peer).locator('.request-preview').isVisible()) !== closed
  )
}
async function compact(peer, key) {
  await activate(peer, button(peer.dock, '收起交互面板'), key)
  await main(peer).waitFor()
  return (
    !(await body(peer).count()) &&
    (await main(peer).getAttribute('aria-expanded')) === 'false' &&
    (await peer.dot.count()) === 1
  )
}
async function command(a, b, r) {
  assert.equal(r.command, 'Synthetic /etc    display')
  check(
    'W18-035',
    (await preview(b).textContent()) ===
      '命令：Synthetic /etc display · 目录：/synthetic · 原因：Panel detail',
    '紧凑摘要按命令、目录、理由排序，合并连续空白',
  )
  check('W18-056', await tone(b, 'ordinary'), '普通命令中的路径词语未被当成额外授权范围')
  const accept = button(b.dock, '同意本次')
  const suppress = (options) =>
    accept.evaluate((el, opts) => {
      const event = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true, bubbles: true, ...opts })
      return Object.keys(opts).every((k) => event[k] === opts[k]) && !el.dispatchEvent(event)
    }, options)
  check(
    'W18-284',
    (await accept.isEnabled()) && (await suppress({ repeat: true })) && clean(a, b),
    '紧凑同意按钮阻止重复 Enter 事件的默认动作，未回答',
  )
  check(
    'W18-285',
    (await accept.isEnabled()) && (await suppress({ isComposing: true })) && clean(a, b),
    '组字期间紧凑同意按钮阻止 Enter 默认动作，未回答',
  )
  await b.activate(main(b))
  await card(b).waitFor()
  const title = (await header(b).innerText()).includes('命令执行审批')
  if (narrow)
    check(
      'W18-943',
      title && (await card(b).isVisible()) && clean(a, b),
      '手机点按合成审批摘要标题只展开，不作答',
    )
  else
    check(
      'W18-942',
      title && (await card(b).isVisible()) && clean(a, b),
      '桌面点击合成审批摘要标题只展开，不作答',
    )
  const selected = button(card(b), '允许本次')
  check(
    'W18-300',
    (await selected.getAttribute('aria-pressed')) === 'true' &&
      (await selected.isEnabled()) &&
      !(await body(b).count()) &&
      clean(a, b),
    '完整命令初始仅高亮允许本次，尚无交付且未挂载正文',
  )
  const origin = card(b).locator('.request-origin')
  check(
    'W18-849',
    !(await origin.isVisible()) &&
      (await origin.getAttribute('title')).includes(b.thread) &&
      (await header(b).isVisible()),
    '展开审批卡隐藏重复来源，原始号仍保留在来源区',
  )
  const subtitle = b.dock.locator('.dialog-header p')
  if (!narrow) {
    await subtitle.hover()
    check(
      'W18-846',
      (await subtitle.getAttribute('title')) === (await subtitle.innerText()) &&
        (await subtitle.innerText()).includes('alpha current'),
      '桌面悬停展开审批副标题，title 保留环境和会话名',
    )
  }
  check('W18-309', await toggle(b), '点击查看详情，挂载完整正文并隐藏短摘要')
  const full = body(b),
    text = code(b, '命令'),
    reason = full.locator('.request-reason')
  const cwd = full.getByText('/synthetic', { exact: true })
  check(
    'W18-027',
    r.approvalKind === 'command' &&
      title &&
      (await text.textContent()) === r.command &&
      (await cwd.innerText()) === r.cwd,
    '命令执行审批按两端请求给出的完整命令和工作目录呈现',
  )
  check(
    'W18-057',
    r.environmentId === 'fixture-env' &&
      (await full.getByText('执行环境：fixture-env', { exact: true }).isVisible()),
    '执行环境标识与合成原始值一致',
  )
  check(
    'W18-059',
    r.reason === 'Panel  detail' && (await reason.textContent()) === r.reason,
    '理由保留连续空白的原始文本',
  )
  check(
    'W18-060',
    (await cwd.evaluate((el) => el.classList.contains('mono'))) && (await cwd.isVisible()),
    '工作目录独立以等宽样式显示',
  )
  check(
    'W18-061',
    (await text.textContent()) === 'Synthetic /etc    display' && (await text.isVisible()),
    '以文本呈现完整命令，保留原始空白',
  )
  check(
    'W18-066',
    (await reason.isVisible()) &&
      !(await text.getAttribute('tabindex')) &&
      !(await full.locator('.request-code-long').count()),
    '短理由直接显示，短命令无需额外长文滚动焦点',
  )
  check('W18-312', await toggle(b), '点击收起详情，卸载正文并恢复摘要')
  check('W18-310', await toggle(b, 'Enter'), '回车打开详情，挂载正文并隐藏摘要')
  check('W18-313', await toggle(b, 'Enter'), '回车收起详情，卸载正文并恢复摘要')
  check('W18-311', await toggle(b, 'Space'), '空格打开详情，挂载正文并隐藏摘要')
  check('W18-314', await toggle(b, 'Space'), '空格收起详情，卸载正文并恢复摘要')
  const negative = button(card(b), '拒绝')
  await negative.focus()
  check(
    'W18-304',
    (await negative.getAttribute('aria-pressed')) === 'true' &&
      (await selected.getAttribute('aria-pressed')) === 'false' &&
      (await card(b).locator('.option').first().textContent()).includes('拒绝') &&
      clean(a, b),
    '焦点切换为拒绝后仅变更候选，否定选项排在允许前，不发决定',
  )
  const folded = await compact(b)
  if (narrow) check('W18-296', folded && clean(a, b), '手机点按收起，紧凑提示和原待办标记保留')
  else check('W18-295', folded && clean(a, b), '桌面点击收起，紧凑提示和原待办标记保留')
  await main(b).press('Space')
  await negative.waitFor()
  check('W18-573', (await focused(negative)) && clean(a, b), '空格展开，聚焦此前选中的合法拒绝，无派发')
  check(
    'W18-303',
    (await negative.getAttribute('aria-pressed')) === 'true' &&
      (await selected.getAttribute('aria-pressed')) === 'false',
    '再次展开同一版本时保留此前的拒绝候选',
  )
  check('W18-580', (await compact(b, 'Enter')) && clean(a, b), '收起按钮回车切回紧凑条，未提交')
  check('W18-578', (await details(b, 'Enter')) && clean(a, b), '紧凑条查看详情回车直接进入并聚焦摘要')
  check('W18-581', (await compact(b, 'Space')) && clean(a, b), '收起按钮空格切回紧凑条，未提交')
  check('W18-579', (await details(b, 'Space')) && clean(a, b), '紧凑条查看详情空格直接进入并聚焦摘要')
  await compact(b)
  check('W18-291', (await details(b)) && clean(a, b), '直接点击查看详情，完整资料展开，焦点在摘要')
  check(
    'W18-308',
    (await body(b).isVisible()) && !(await card(b).locator('.request-preview').count()) && clean(a, b),
    '从紧凑条指定查看时正文已挂载且不重复展示摘要',
  )
  const composer = b.page.getByLabel('会话消息输入', { exact: true })
  await composer.focus()
  await main(b).waitFor()
  check(
    'W18-297',
    (await focused(composer)) && !(await card(b).count()) && clean(a, b),
    '聊天输入获焦时收起浮窗且不夺回焦点',
  )
}
async function kinds(a, b, legacy) {
  await display(a, b, 'writeStdin', async (r) => {
    check(
      'W18-042',
      r.approvalKind === 'writeStdin' && (await tone(b, 'danger')),
      '终端输入合成审批标为高风险，未调用终端',
    )
    await details(b)
    check(
      'W18-028',
      (await header(b).innerText()).includes('向终端输入审批') &&
        (await code(b, '命令').textContent()) === r.command &&
        (await tone(b, 'danger')),
      '终端输入详情保留原生标签，展开后仍为高风险',
    )
  })
  await display(a, b, 'humanCommand', async (r) => {
    check(
      'W18-052',
      r.approvalKind === 'humanCommand' && (await tone(b, 'permission')),
      '人工确认的紧凑条标明权限',
    )
    await details(b)
    check(
      'W18-029',
      (await header(b).innerText()).includes('人工确认审批') &&
        !r.options.includes('acceptForSession') &&
        !(await button(card(b), '本会话内允许').count()),
      '人工确认既不提供也不展示会话级允许',
    )
  })
  await display(a, b, 'network', async (r) => {
    const text = await preview(b).textContent()
    check(
      'W18-038',
      text.includes('网络访问请求') && text.endsWith('… · 查看详情') && !text.includes('fixture.invalid'),
      '网络审批只在摘要标示类别和另有详情，未嵌入主机对象',
    )
    check(
      'W18-053',
      r.networkContext.host === 'fixture.invalid' && (await tone(b, 'permission')),
      '单独网络申请标明权限',
    )
    await details(b)
    const context = await code(b, '网络访问上下文').textContent()
    check(
      'W18-030',
      (await header(b).innerText()).includes('网络访问审批') &&
        JSON.parse(context).host === 'fixture.invalid' &&
        JSON.parse(context).protocol === 'https',
      '核对网络主机与协议，未访问外部地址',
    )
    check(
      'W18-062',
      context === JSON.stringify(r.networkContext, null, 2),
      '完整网络对象使用两空格缩进原文展示',
    )
  })
  await display(a, b, 'file', async (r) => {
    const text = await preview(b).textContent()
    check(
      'W18-037',
      text.includes('sample.txt') && text.endsWith('… · 查看详情') && !text.includes('+new'),
      '摘要含文件名与另有详情提示，不直接展示差异正文',
    )
    check(
      'W18-051',
      r.method === 'item/fileChange/requestApproval' && (await tone(b, 'permission')),
      '合成文件修改以权限标签提示',
    )
    await details(b)
    const list = await code(b, '文件变更').textContent(),
      diff = await code(b, 'Diff').textContent()
    check(
      'W18-031',
      (await header(b).innerText()).includes('文件修改审批') &&
        list.includes('sample.txt') &&
        diff.includes('-prior\n+new'),
      '文件审批包含与原始项绑定的变更文件和差异',
    )
    check(
      'W18-058',
      r.grantRoot === '/synthetic/answer' &&
        (await body(b)
          .getByText('请求写入范围：' + r.grantRoot, { exact: true })
          .isVisible()),
      '逐字展示写入申请范围，没有修改文件',
    )
    check(
      'W18-064',
      list === r.fileChanges && (await body(b).getByText('待修改文件', { exact: true }).isVisible()),
      '文件区逐字采用服务返回的文件变更文本',
    )
    check(
      'W18-065',
      diff === r.diff && (await body(b).getByText('修改 Diff', { exact: true }).isVisible()),
      '审批专用差异与服务端对应请求一致',
    )
  })
  await display(a, b, 'permission', async (r) => {
    const text = await preview(b).textContent()
    check(
      'W18-039',
      text.includes('权限申请') && text.endsWith('… · 查看详情') && !text.includes('fileSystem'),
      '摘要标明权限类别与详情入口，未嵌入权限对象',
    )
    check(
      'W18-050',
      r.method === 'item/permissions/requestApproval' && (await tone(b, 'permission')),
      '本轮权限申请展示权限标签',
    )
    await details(b)
    const data = await code(b, '权限申请').textContent()
    check(
      'W18-032',
      (await header(b).innerText()).includes('权限申请') &&
        JSON.parse(data).network.enabled === true &&
        one(JSON.parse(data).fileSystem.write) === '/synthetic/answer',
      '独立权限展示合成网络及文件写入范围，未授予权限',
    )
    check(
      'W18-063',
      data === JSON.stringify(r.permissions, null, 2),
      '所有权限字段均按服务端顺序以两空格缩进展示',
    )
  })
  await display(a, b, 'mcp', async (r) => {
    if (legacy) {
      check(
        'FE7-context-RUST-BLOCKED-mcp',
        r.contextIncomplete && !r.options.length && !(await button(b.dock, '同意本次').count()),
        'BLOCKED 未取得支持的 MCP 审批资料，仅核实未展示批准控件',
      )
      return
    }
    check('W18-049', r.approvalKind === 'mcpTool' && (await tone(b, 'permission')), '工具确认显示权限标记')
    await b.activate(main(b))
    await body(b).waitFor()
    check(
      'W18-301',
      !(await card(b).locator('.option.chosen').count()) &&
        (await button(card(b), '允许本次').isEnabled()) &&
        (await focused(card(b).getByRole('group', { name: '审批选项', exact: true }))) &&
        clean(a, b),
      '工具审批焦点落在选项组，不默认选中允许',
    )
    check(
      'W18-307',
      (await summary(b).innerText()) === '收起详情' && (await body(b).isVisible()),
      '展开工具审批后原生详情直接打开',
    )
    check(
      'W18-033',
      (await header(b).innerText()).includes('synthetic.inactive') &&
        (await body(b).locator('.request-reason').textContent()) === r.reason &&
        r.reason.includes('display only'),
      '工具确认标题含合成服务与工具名，正文只显示原生允许的展示参数',
    )
  })
}
async function large(a, b, r) {
  check(
    'W18-036',
    (await preview(b).textContent()) === '命令：' + 'L'.repeat(107) + '… · 查看详情',
    '超长命令摘要保留前 110 个码点和查看详情提示',
  )
  await details(b)
  const reason = code(b, '原因'),
    command = code(b, '命令')
  check(
    'W18-067',
    r.reason.length === 9200 &&
      r.command.length === 9100 &&
      (await reason.textContent()) === r.reason &&
      (await command.textContent()) === r.command &&
      (await reason.getAttribute('tabindex')) === '0' &&
      (await command.getAttribute('tabindex')) === '0',
    '长理由和长命令完整呈现为独立 pre，两个区域均可通过 Tab 到达',
  )
  const scroll = async () => {
    const box = card(b).locator('details')
    const before = await box.evaluate((el) => {
      el.scrollTop = 0
      return el.clientHeight > 0 && el.scrollHeight > el.clientHeight
    })
    await box.evaluate((el) => (el.scrollTop = el.scrollHeight))
    return (
      before &&
      (await box.evaluate(
        (el) => el.scrollTop > 0 && Math.abs(el.scrollTop + el.clientHeight - el.scrollHeight) < 2,
      )) &&
      (await card(b)
        .locator('.option')
        .evaluateAll(
          (buttons) =>
            buttons.length === 4 &&
            buttons.every((el) => {
              const r = el.getBoundingClientRect()
              return r.top >= 0 && r.bottom <= innerHeight + 1 && r.height > 0
            }),
        )) &&
      clean(a, b)
    )
  }
  if (narrow) {
    check('W18-069', await scroll(), '窄屏竖向长审批独立滚到末端，全部决定保留在可视区')
    await b.page.setViewportSize({ width: 844, height: 390 })
    await b.page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    check('W18-070', await scroll(), '窄屏横向长审批独立滚到末端，全部决定保留在可视区')
    await b.page.setViewportSize({ width: 390, height: 844 })
  } else check('W18-068', await scroll(), '桌面长审批独立滚到末端，全部决定保留在可视区')
}
async function risk(a, b) {
  const probe = (id, expected, verify) =>
    display(a, b, id, async (r) => {
      assert.equal(r.command, 'Display label ' + id)
      assert.ok(!r.contextIncomplete)
      verify((await tone(b, expected)) && clean(a, b), r)
    })
  await probe('grant-root', 'danger', (ok, r) =>
    check('W18-043', ok && r.grantRoot === '/', '根写入范围单独触发高风险，未授权'),
  )
  await probe('read-list', 'danger', (ok, r) =>
    check(
      'W18-044',
      ok && one(r.permissions.fileSystem.read) === '/etc',
      '读取范围单独触发高风险，未授予权限',
    ),
  )
  await probe('write-list', 'danger', (ok, r) =>
    check('W18-045', ok && one(r.permissions.fileSystem.write) === '/var', '写入范围单独触发高风险，未授权'),
  )
  const entry = (r) => one(r.permissions.fileSystem.entries)
  await probe('listed', 'danger', (ok, r) =>
    check('W18-046', ok && entry(r).path.path === '/usr', '按条声明的读路径触发高风险'),
  )
  await probe('pattern', 'danger', (ok, r) =>
    check('W18-047', ok && entry(r).path.pattern === '/**', '宽范围通配模式触发高风险'),
  )
  await probe('root-kind', 'danger', (ok, r) =>
    check('W18-048', ok && entry(r).path.value.kind === 'root', '特殊根目录权限触发高风险'),
  )
  await probe('extra', 'permission', (ok, r) =>
    check('W18-054', ok && r.permissions.network.enabled, '仅添加非空权限对象即显示权限标签'),
  )
  await probe('grant', 'permission', (ok, r) =>
    check('W18-055', ok && r.grantRoot === '/synthetic/sample', '非宽范围的非空写入根显示权限标签'),
  )
  await probe('nulls', 'ordinary', (ok, r) =>
    check('W18-861', ok && r.permissions === null, '顶层权限为 null 时保留普通提示，未覆盖数组类型'),
  )
  await probe('empty', 'ordinary', (ok, r) =>
    check(
      'W18-862',
      ok && !Object.keys(r.permissions.fileSystem).length && r.permissions.network === null,
      '无实质内容的权限字段未触发权限标记',
    ),
  )
  await probe('other-access', 'permission', (ok, r) =>
    check(
      'W18-863',
      ok && entry(r).access === 'none' && entry(r).path.path === '/',
      '非读写条目未仅凭根路径标为高风险',
    ),
  )
  await probe('other-kind', 'permission', (ok, r) =>
    check(
      'W18-864',
      ok && entry(r).path.value.kind === 'project',
      '非根特殊路径保留权限提示，未误报根目录高风险',
    ),
  )
}
const valid = (r) => /^[0-9a-f]{64}$/.test(r.contextVersion)
async function incomplete(a, b, legacy) {
  await display(a, b, 'only-cancel', async (r) =>
    check(
      'W18-281',
      one(r.options) === 'cancel' &&
        !(await button(b.dock, '拒绝').count()) &&
        (await button(b.dock, '拒绝并中断').isEnabled()) &&
        clean(a, b),
      '仅有 cancel 时显示拒绝并中断，未显示普通拒绝',
    ),
  )
  await display(a, b, 'only-decline', async (r) =>
    check(
      'W18-283',
      one(r.options) === 'decline' &&
        !(await button(b.dock, '同意本次').count()) &&
        (await button(b.dock, '拒绝').isEnabled()) &&
        clean(a, b),
      '仅有拒绝动作的合成审批不显示批准入口',
    ),
  )
  const review = async (r) => {
    const blocked =
      r.contextIncomplete &&
      r.options.join() === 'decline,cancel' &&
      !(await button(b.dock, '同意本次').count())
    const quick = await button(b.dock, '拒绝').isEnabled()
    await details(b)
    const negative = await button(card(b), '拒绝').isEnabled()
    const interrupted = await button(card(b), '拒绝并中断').isEnabled()
    const limited =
      blocked &&
      !(await button(card(b), '允许本次').count()) &&
      !(await button(card(b), '本会话内允许').count())
    const disabled = !quick && !negative && !interrupted
    return { limited, disabled, active: quick && negative && interrupted }
  }
  await display(a, b, 'missing', async (r) => {
    const message = await preview(b).innerText()
    check('W18-041', r.contextIncomplete && (await tone(b, 'danger')), '命令资料不全时明确标为高风险')
    const { limited, active } = await review(r)
    const missing = await card(b)
      .getByText('尚未取得完整审批上下文，请稍后刷新或在原终端核对。', { exact: true })
      .isVisible()
    check(
      'W18-040',
      limited && missing && message === '审批上下文不完整，不能同意。',
      '紧凑与展开均警示缺失内容，未出现批准动作',
    )
    check('W18-025', missing && r.contextIssue === 'missing' && limited, '缺失命令提醒重新核对，只留否定选项')
    check(
      'W18-851',
      valid(r) && active && limited && clean(a, b),
      '缺少命令但已签发有效版本，紧凑与详情只允许原生否定决定，未触发答复',
    )
  })
  await displayContext(legacy, a, b, 'unknown', async (r) => {
    const { limited, disabled } = await review(r)
    if (legacy) {
      check(
        'FE7-RUST-BLOCKED-unknown',
        limited && disabled && valid(r) && r.contextIssue === 'missing' && clean(a, b),
        'BLOCKED Rust 将未知审批类别标为资料缺失，虽然有版本，界面仍禁用全部决定',
      )
    } else {
      check(
        'W18-026',
        limited &&
          disabled &&
          r.contextIssue === 'unsupported' &&
          (await card(b)
            .getByText('此类审批暂不支持远程处理，请在原终端核对。', { exact: true })
            .isVisible()),
        '未知审批类别要求回原终端核对，全部决定不可用',
      )
      check(
        'W18-852',
        !valid(r) && disabled && limited && clean(a, b),
        '仅核对未支持类别缺少有效版本时，紧凑和展开的否定动作均禁用',
      )
    }
  })
  await displayContext(legacy, a, b, 'file-missing', async (r) => {
    const { limited, disabled } = await review(r)
    assert.ok(r.contextIssue === 'missing' && !r.fileChanges && !r.diff)
    if (legacy)
      check(
        'FE7-RUST-BLOCKED-version-853',
        r.contextIssue === 'missing' && valid(r) && clean(a, b),
        'BLOCKED Rust 对缺少原始文件差异的请求仍签发有效格式版本。此项只记录服务端差距',
      )
    else assert.ok(!r.contextVersion)
    check(
      'W18-853',
      limited && disabled && clean(a, b),
      '缺少原始文件差异，紧凑与详情均禁用否定动作，两个设备未发出答复',
    )
  })
  await displayContext(legacy, a, b, 'oversize', async (r) => {
    const { limited, disabled } = await review(r)
    check(
      'W18-024',
      r.contextIssue === 'oversize' &&
        !r.options.includes('accept') &&
        (r.command?.length ?? 0) < 266 * 1024 &&
        limited &&
        (await card(b)
          .getByText('审批内容超过完整展示上限，请在原终端核对后处理。', { exact: true })
          .isVisible()),
      '超限审批未直接展示完整长文，提示原终端核对，没有肯定选项',
    )
    if (legacy)
      check(
        'FE7-RUST-BLOCKED-version-854',
        r.contextIssue === 'oversize' && valid(r) && clean(a, b),
        'BLOCKED Rust 对审批超出展示上限的请求仍签发有效格式版本。此项只记录服务端差距',
      )
    else assert.ok(!r.contextVersion)
    check(
      'W18-854',
      limited && disabled && clean(a, b),
      '审批超出展示上限，紧凑与详情均禁用否定动作，两个设备未发出答复',
    )
  })
}

async function verify(a, b, requireCurrent = false) {
  const legacy = mode === 'rust' && !requireCurrent
  check(
    'FE7-context-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '双设备同一目标、代次和会话，禁止所有交互响应',
  )
  seen.add(a.first.key)
  await Promise.all([open(a), open(b)])
  await stage('ready')
  await cleared(a, b)
  await display(a, b, 'command', (r) => command(a, b, r))
  await kinds(a, b, legacy)
  await display(a, b, 'large', (r) => large(a, b, r))
  await risk(a, b)
  await incomplete(a, b, legacy)
  await stage('final')
  check(
    'FE7-context-final',
    clean(a, b) && seen.size === 27,
    '所有场景均由隔离目标显式撤下，两个设备无答复请求',
  )
}
if (process.argv[1] === import.meta.filename)
  await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
export { verify }
