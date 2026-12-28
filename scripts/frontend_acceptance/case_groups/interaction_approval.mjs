import { check } from './check.mjs'

// Same synthetic object before the visible decision and after its HTTP receipt.
// Keep only the fields used by the expectations, never write the request to evidence.
const displayed = new WeakMap()

export async function inspect(panel, request) {
  const detail = panel.locator('.request-approval-details[open]')
  const field = (label) => detail.getByLabel(label + '完整内容').allTextContents()
  displayed.set(request, {
    title: await detail.locator('summary').getAttribute('data-title'),
    labels: await panel.locator('.interaction-tone-label').allTextContents(),
    cwd: await detail.locator('p.mono').allTextContents(),
    command: await field('命令'),
    network: await field('网络访问上下文'),
    files: await field('文件变更'),
    diff: await field('Diff'),
    permissions: await field('权限申请'),
    offers: await panel.locator('.request-card .option:enabled span:nth-child(2)').allTextContents(),
  })
}

export function receipt(request, result, commandWrites) {
  const view = displayed.get(request)
  displayed.delete(request)
  const response = [
    view.title,
    result.target,
    result.key,
    result.body.choice,
    result.body.contextVersion,
    result.body.connectionEpoch,
    result.body.answers,
    result.body.dismiss,
    commandWrites.length,
  ]
  const expected = (choice) => [
    request.title,
    'east',
    request.key,
    choice,
    request.contextVersion,
    'east-epoch',
    undefined,
    undefined,
    0,
  ]
  switch (request.key) {
    case 'synthetic-command':
      check(
        'W18-027',
        [response, view.command, view.cwd],
        [expected('acceptForSession'), [request.command], [request.cwd]],
      )
      break
    case 'synthetic-writeStdin':
      check(
        'W18-028',
        [response, view.command, view.labels],
        [expected('decline'), [request.command], ['高风险']],
      )
      break
    case 'synthetic-humanCommand':
      check('W18-029', [response, view.offers], [expected('cancel'), ['拒绝', '拒绝并中断', '允许本次']])
      break
    case 'synthetic-network':
      check(
        'W18-030',
        [response, view.network],
        [expected('accept'), [JSON.stringify({ host: 'example.invalid', protocol: 'https' }, null, 2)]],
      )
      break
    case 'synthetic-file':
      check(
        'W18-031',
        [response, view.files, view.diff],
        [expected('cancel'), [request.fileChanges], [request.diff]],
      )
      break
    case 'synthetic-permissions':
      check(
        'W18-032',
        [response, view.permissions],
        [expected('accept'), [JSON.stringify(request.permissions, null, 2)]],
      )
      break
  }
}

export async function toolDetails(p, tool) {
  const detail = p.locator('.request-approval-details[open]')
  check(
    'W18-033',
    [
      await detail.locator('summary').getAttribute('data-title'),
      await detail.locator('.request-reason').textContent(),
      await detail.getByLabel('命令完整内容').count(),
    ],
    [tool.title, tool.reason, 0],
  )
}

export async function source(p) {
  // Response-time subagent authorization is a separate server-side check.
  check(
    'W18-034',
    [
      await p.locator('.request-card strong').first().textContent(),
      await p.locator('.request-origin').getAttribute('title'),
    ],
    ['子代理 · 文件修改审批', '来源会话：演示会话 · 演示环境 · ID: demo-id'],
  )
}

export async function summaries(p, actual, tool) {
  const full =
    tool.title +
    ' · 命令：动作 · 文件：文件 · 写入范围：范围 · 网络访问请求 · 权限申请 · 目录：目录 · 原因：理由… · 查看详情'
  check('W18-035', actual.slice(0, 3), [full, '命令：A … · 查看详情', '命令：' + '🌱'.repeat(107)])
  check('W18-036', actual[3], '命令：' + '🌱'.repeat(107) + '… · 查看详情')
  const snippets = await p.evaluate(async () => {
    const { approvalSummary } = await import('/src/features/interactions/approvals/approvalPresentation.ts')
    const base = { method: 'item/commandExecution/requestApproval' }
    return [
      { method: 'item/fileChange/requestApproval', fileChanges: 'demo', diff: '+ a' },
      { networkContext: { host: 'example.invalid', protocol: 'https' } },
      { permissions: { fileSystem: { read: ['/fixture/scope'] } } },
    ].map((extra) => approvalSummary({ ...base, ...extra }))
  })
  check('W18-037', snippets[0], '文件：demo… · 查看详情')
  check('W18-038', snippets[1], '网络访问请求… · 查看详情')
  check('W18-039', snippets[2], '权限申请… · 查看详情')
}

export async function incomplete(p, reason, request) {
  const intro = await p.evaluate(
    async (req) => {
      const { approvalSummary } = await import('/src/features/interactions/approvals/approvalPresentation.ts')
      return approvalSummary(req)
    },
    { ...request, contextIncomplete: true, contextIssue: reason },
  )
  const messages = {
    missing: '尚未取得完整审批上下文，请稍后刷新或在原终端核对。',
    oversize: '审批内容超过完整展示上限，请在原终端核对后处理。',
    unsupported: '此类审批暂不支持远程处理，请在原终端核对。',
  }
  check(
    'W18-040',
    [
      intro,
      await p.locator('.request-content .error:not([role])').textContent(),
      await p.locator('.option.chosen').count(),
      await p.locator('.option:enabled').filter({ hasText: '允许' }).count(),
    ],
    ['审批上下文不完整，不能同意。', messages[reason], 0, 0],
  )
}

export async function tones(p, kinds, mount, patch) {
  const system = (fileSystem) => ({ permissions: { fileSystem } })
  const entry = (access, path) => system({ entries: [{ access, path }] })
  const danger = ['danger', ['高风险']]
  const permission = ['permission', ['权限']]
  const ordinary = ['ordinary', []]
  const samples = [
    ['W18-041', { ...kinds[5], contextIncomplete: true }, danger],
    ['W18-042', { ...kinds[1], networkContext: kinds[3].networkContext }, danger],
    ...[
      '/',
      '/**',
      '~',
      '~/**',
      '$HOME',
      '/usr',
      '/etc/sample',
      '/home/example/**',
      '/proc/sample',
      '/opt',
      '/var',
      '/dev',
    ].map((grantRoot) => ['W18-043', { grantRoot }, danger]),
    ['W18-044', system({ read: ['/fixture', '/etc'] }), danger],
    ['W18-045', system({ write: ['/home/example'] }), danger],
    ['W18-046', entry('read', { type: 'path', path: '/usr' }), danger],
    ['W18-047', entry('write', { type: 'glob_pattern', pattern: '/**' }), danger],
    ['W18-048', entry('read', { type: 'special', value: { kind: 'root' } }), danger],
    ['W18-049', kinds[6], permission],
    ['W18-050', { ...kinds[5], permissions: undefined }, permission],
    ['W18-051', kinds[4], permission],
    ['W18-052', kinds[2], permission],
    ['W18-053', kinds[3], permission],
    ['W18-054', { permissions: { network: { enabled: true } } }, permission],
    ['W18-055', { grantRoot: '/fixture/target' }, permission],
    ['W18-056', { command: '文本中的 /etc、/usr 和 /**' }, ordinary],
    ['W18-861', { permissions: ['/etc'] }, ordinary],
    ['W18-862', { permissions: { fileSystem: {}, network: [], other: null } }, ordinary],
    ['W18-863', entry('none', { type: 'path', path: '/etc' }), permission],
    ['W18-864', entry('read', { type: 'unknown', path: '/etc' }), permission],
  ]
  await mount(
    p,
    'features/interactions/InteractionPanel.vue',
    { title: '示例会话', subtitle: '示例环境', dock: true, quickRequest: kinds[0] },
    ['quickAnswer'],
  )
  const panel = p.locator('.interaction-dock-host')
  for (const [id, changes, expectation] of samples) {
    await patch(p, { quickRequest: { ...kinds[0], ...changes } })
    check(
      id,
      [
        await panel.getAttribute('data-tone'),
        await panel.locator('.interaction-tone-label').allTextContents(),
      ],
      expectation,
    )
  }
}

export async function fields(content, request) {
  const label = async (name) => content.getByLabel(name + '完整内容').textContent()
  const paths = await content.locator('p.mono').allTextContents()
  check('W18-057', paths[0], '执行环境：' + request.environmentId)
  check('W18-058', paths[1], '请求写入范围：' + request.grantRoot)
  check('W18-059', await content.locator('.request-reason').textContent(), request.reason)
  check('W18-062', await label('网络访问上下文'), JSON.stringify(request.networkContext, null, 2))
  check('W18-063', await label('权限申请'), JSON.stringify(request.permissions, null, 2))
  const files = content.locator('.request-files')
  check(
    'W18-064',
    [
      await files.first().locator('b').textContent(),
      await files.first().getByLabel('文件变更完整内容').textContent(),
    ],
    ['待修改文件', request.fileChanges],
  )
  check(
    'W18-065',
    [
      await files.last().locator('b').textContent(),
      await files.last().getByLabel('Diff完整内容').textContent(),
    ],
    ['修改 Diff', request.diff],
  )
}

export async function command(details, approval) {
  check('W18-060', await details.locator('p.mono').textContent(), approval.cwd)
  check('W18-061', await details.locator('pre[aria-label="命令完整内容"]').textContent(), approval.command)
}

export async function bounded(content) {
  const command = content.getByLabel('命令完整内容')
  check(
    'W18-066',
    [
      await command.getAttribute('tabindex'),
      await command.textContent(),
      await content.locator('.request-reason').textContent(),
      await content.getByLabel('原因完整内容').count(),
    ],
    [null, 'a'.repeat(8192), 'b'.repeat(8192), 0],
  )
}

export async function longText(content, long) {
  await content.waitFor()
  const values = await content
    .locator('pre')
    .evaluateAll((rows, long) => rows.map((el) => [el.ariaLabel, el.tabIndex, el.textContent === long]), long)
  check('W18-067', values, [
    ['原因完整内容', 0, true],
    ['命令完整内容', 0, true],
  ])
}

export async function layout(ctx, file, tick, workbench) {
  await reviewLayout(ctx, file, tick, [['W18-068', 1280, 800]])
  await workbench(
    async (phone) => {
      await phone.open()
      await reviewLayout(phone, file, tick, [
        ['W18-069', 390, 720],
        ['W18-069', 320, 568],
        ['W18-070', 844, 390],
        ['W18-070', 667, 320],
        ['W18-070', 844, 300],
      ])
    },
    { hasTouch: true, viewport: { width: 390, height: 720 } },
  )
}

async function reviewLayout(ctx, file, tick, sizes) {
  const { page: p, controls, versions, a, publish, windowWrites } = ctx
  const before = windowWrites.length
  const request = {
    ...file,
    key: 'details-layout',
    fileChanges: 'fixture.txt\n'.repeat(75),
    diff: '+ fixture\n'.repeat(900) + '+ final',
  }
  controls.windowFixtures = { east: [request], west: [] }
  Object.assign(a, {
    pendingKeys: [request.key],
    pendingCount: 1,
    needsAttention: true,
    blockingAttention: true,
  })
  versions.east.revision++
  publish()
  const stack = p.locator('.interaction-window-stack')
  await stack.getByRole('button', { name: '查看详情', exact: true }).click()
  const details = stack.locator('.request-approval-details[open]')
  await details.getByLabel('Diff完整内容').waitFor()
  for (const [id, width, height] of sizes) {
    await p.setViewportSize({ width, height })
    await tick(p)
    // Compare hit areas before and after scrolling the review. Do not use click
    // to measure visibility because Playwright scrolls its target into view.
    const measured = await details.evaluate(async (review, diff) => {
      const card = review.closest('.request-card')
      const host = review.closest('.interaction-window-stack')
      const editor = document.querySelector('.composer textarea')
      const buttons = Array.from(card.querySelectorAll('button.option'))
      const end = review.querySelector('[aria-label="Diff完整内容"]')
      const unobstructed = () =>
        buttons.every((button) => {
          const b = button.getBoundingClientRect()
          return [b.top + 2, b.bottom - 2].every((y) =>
            button.contains(document.elementFromPoint(b.left + b.width / 2, y)),
          )
        }) && host.getBoundingClientRect().bottom <= editor.getBoundingClientRect().top
      // A resize schedules the workspace and then the stack anchor in separate frames.
      for (let frame = 0; frame < 90 && (!unobstructed() || review.clientHeight < 32); frame++) {
        await new Promise((resolve) => requestAnimationFrame(resolve))
      }
      review.scrollTop = 0
      const y = buttons.map((el) => el.getBoundingClientRect().top)
      const start = unobstructed()
      review.scrollTop = review.scrollHeight
      await new Promise((resolve) => requestAnimationFrame(resolve))
      return [
        buttons.length,
        start,
        unobstructed(),
        review.clientHeight >= 32 && review.scrollTop > 0,
        buttons.every((el, i) => el.getBoundingClientRect().top === y[i]),
        end.textContent === diff &&
          end.getBoundingClientRect().bottom <= review.getBoundingClientRect().bottom + 1,
      ]
    }, request.diff)
    check(
      id,
      [p.viewportSize(), measured, windowWrites.length - before],
      [{ width, height }, [4, true, true, true, true, true], 0],
    )
  }
}
