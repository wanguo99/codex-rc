import { check } from './check.mjs'

const requests = new WeakMap()
export function observe(page) {
  const list = []
  requests.set(page, list)
  page.on('request', (r) => {
    if (new URL(r.url()).pathname.endsWith('/project-files')) list.push(r.method())
  })
}
export async function separate(p, add, trigger, writes) {
  observe(p)
  check('W16-154', [await add.isDisabled(), await trigger.isEnabled(), writes], [true, true, []])
}
export async function picker(method, picker, writes) {
  const id = { tap: 'W16-161', click: 'W16-160' }[method]
  check(id, [picker.isMultiple(), await picker.element().getAttribute('accept'), writes], [true, null, []])
}
export async function close(action, p, trigger, upload, writes) {
  if (action === 'Escape') return
  const id = { picker: 'W16-164', toggle: 'W16-157', outside: 'W16-159' }[action]
  check(
    id,
    [await trigger.getAttribute('aria-expanded'), await upload.isVisible(), requests.get(p), writes],
    ['false', false, [], []],
  )
}
export async function invalid(size, picker, p, posts, name, writes) {
  const id = { 0: 'W16-167', 25: 'W16-168' }[size]
  check(
    id,
    [
      await p.getByText('文件为空或超过工程上传限制，未上传 · ' + name, { exact: true }).isVisible(),
      await picker.element().inputValue(),
      posts,
      writes,
    ],
    [true, '', 0, []],
  )
}
export async function done(p, received, bodies, name, epoch, input, writes) {
  check(
    'W16-162',
    [received.length, received[0].slice(0, 3), writes],
    [1, ['POST', '/api/v2/targets/east/threads/shared/project-files', epoch], []],
  )
  check(
    'W16-201',
    [received[0].slice(3), requests.get(p), bodies.map((b) => b.equals(Buffer.alloc(24, 97)))],
    [[encodeURIComponent(name), 'application/octet-stream', true, 24], ['POST'], [true]],
  )
  check(
    'W16-187',
    [await p.getByText('已上传到工程目录 · ' + name).isVisible(), await input.inputValue(), writes],
    [true, '不随文件提交', []],
  )
}
export async function error([code, data], message, index, status, count, choices, input, writes) {
  const cases = [
    ['W16-203', 201, '另一个文件.bin', 4],
    ['W16-204', 201, '测试.bin', 3],
    ['W16-205', 201],
    ['W16-206', 200, '测试.bin', 4],
    ['W16-207', 409],
    ['W16-208', 403],
    ['W16-212', 409],
    ['W16-209', 422],
    ['W16-210', 429],
    ['W16-211', 503],
    ['W16-215', 0],
  ]
  const [id, expected, name, size] = cases[index]
  const line = await status.innerText()
  check(
    id,
    [
      code,
      data?.name,
      data?.size,
      line.startsWith('已完成 0/2，已停止 · 测试.bin · '),
      line.includes(message),
      count,
      choices,
      await input.inputValue(),
      writes,
    ],
    [expected, name, size, true, true, index + 1, index + 1, '保留', []],
  )
}
export async function start(p, progress, panel, add, more, writes) {
  check(
    'W16-182',
    [
      await panel.getByText('1/3 · 第一项.bin').isVisible(),
      await progress.getAttribute('value'),
      await p.evaluate(() => window.records.map((r) => r.file.name)),
    ],
    [true, '0', ['第一项.bin']],
  )
  check(
    'W16-183',
    [await add.isDisabled(), await more.isDisabled(), await p.locator('button.send').isEnabled(), writes],
    [true, true, true, []],
  )
}
export async function stopped(page, cancelled, writes) {
  check(
    'W16-191',
    [
      await page.evaluate(() => window.records.map((r) => [r.file.name, !!r.cancelled])),
      await cancelled.isVisible(),
      writes,
    ],
    [
      [
        ['第一项.bin', false],
        ['第二项.bin', true],
      ],
      true,
      [],
    ],
  )
}
export async function switched(p, writes) {
  check(
    'W16-193',
    [
      await p.evaluate(() => window.records.map((r) => [r.file.name, !!r.cancelled])),
      await p.locator('.project-upload-progress').count(),
      await p.getByText(/B.bin/).count(),
      writes,
    ],
    [[['B.bin', true]], 0, 0, []],
  )
}
export async function guards(states, workbench, limited, choose, ready) {
  check('W16-179', states.slice(0, 2), [
    [null, 0],
    [null, 0],
  ])
  check('W16-180', states[2], [null, false, 0])
  check('W16-195', states.slice(3, 6), [[1, 0, 0], true, [false, null]])
  check('W16-166', states[6], [1, 1, ''])
  check('W16-178', states[3], [1, 0, 0])

  // Confirm two unmodified originals through the real upload UI. Hold the
  // first synthetic reply until the second would have started in parallel.
  await workbench(async ({ page, open, commandWrites, assetServer }) => {
    const files = ['first.txt', 'second.txt'].map((name, i) => ({
      name,
      mimeType: 'text/plain',
      buffer: Buffer.from('  raw' + i + '\r\n'),
    }))
    const seen = []
    const gate = Promise.withResolvers(),
      started = Promise.withResolvers()
    await page.route('**/project-files?*', (route) => route.continue())
    assetServer.serveApi(async (route) => {
      const request = route.request(),
        i = seen.length
      const name = decodeURIComponent(request.headers()['x-rc-file-name'])
      const projectDirectoryVersion = request.headers()['x-rc-project-directory-version']
      check('W16-178', projectDirectoryVersion, 'a'.repeat(64))
      seen.push([name, request.postDataBuffer().equals(files[i].buffer)])
      started.resolve()
      if (!i) await gate.promise
      await route.fulfill({
        status: 201,
        json: { name, size: files[i].buffer.length, projectDirectoryVersion },
      })
    })
    await ready(page, open)
    await (await choose(page, true)).setFiles(files)
    const dialog = page.getByRole('dialog', { name: '附件超限' })
    const yes = dialog.getByRole('button', { name: '上传原文件' })
    await yes.waitFor()
    const prior = seen.length
    try {
      await yes.click()
      await page.getByText('1/2 · first.txt', { exact: true }).waitFor()
      await page.locator('.project-upload-progress').getByRole('progressbar').waitFor()
      await started.promise
      check('W16-178', [prior, seen, await dialog.count()], [0, [['first.txt', true]], 0])
    } finally {
      gate.resolve()
    }
    await page.getByText('已上传到工程目录 2/2 · second.txt').waitFor()
    check(
      'W16-178',
      [seen, commandWrites],
      [
        [
          ['first.txt', true],
          ['second.txt', true],
        ],
        [],
      ],
    )
  }, limited)
}

export async function identity(page, info) {
  const [device, ready, aborted, requests, stale, unauthorized, conflict] = info.out
  check('W16-198', [device, requests], [[409, '登录会话已变化。', null, null], 0])
  check('W16-199', [ready, requests], [[403, '连接状态待核对，请恢复后重新操作。', null, null], 0])
  check('W16-200', [aborted, requests], [[null, '已主动取消', null, null], 0])
  check('W16-213', [stale, info.progress], [[409, '登录会话已变化。', null, null], []])
  check('W16-214', [unauthorized, info.expired], [[401, '合成错误', 'FIXTURE', null], 1])
  check('W16-212', conflict, [409, '合成错误', 'FIXTURE', null])

  const result = await page.evaluate(async () => {
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const adapter = new ApiV2Adapter()
    const original = window.records.length
    const ctl = new AbortController()
    const signal = ctl.signal
    const released = []
    const remove = signal.removeEventListener.bind(signal)
    signal.removeEventListener = (type, ...args) => {
      released.push(type)
      remove(type, ...args)
    }
    const progress = []
    const job = adapter.uploadProjectFile(
      { target: 't', epoch: 'e', threadId: 's' },
      new File(['abc'], 'isolated.txt'),
      'a'.repeat(64),
      signal,
      (x) => progress.push(x),
    )
    const xhr = window.records.at(-1)
    const reason = new Error('caller')
    ctl.abort(reason)
    xhr.report(1)
    const same = await job.then(
      () => false,
      (error) => error === reason,
    )
    return [window.records.length - original, xhr.cancelled, same, released, progress]
  })
  check('W16-216', result, [1, true, true, ['abort'], []])
}
export async function directory(yes, posts, writes) {
  check('W16-179', [await yes.isDisabled(), posts, writes], [true, 0, []])
}
export async function inline(page, panel, writes) {
  check(
    'W16-038',
    [await panel.isVisible(), await page.locator('.attached-file span').innerText(), writes],
    [true, 'f', []],
  )
  check(
    'W16-171',
    [
      await page.getByText(/暂时无法上传到工程目录/).isVisible(),
      await page.getByRole('dialog', { name: '附件超限' }).count(),
      await page.evaluate(() => window.records.length),
    ],
    [true, 0, 1],
  )
}
export async function open(page, trigger, project, writes) {
  check(
    'W16-224',
    [
      await trigger.getAttribute('aria-expanded'),
      await project.isVisible(),
      await page.getByRole('button', { name: '移除文件 文档.txt' }).isVisible(),
      writes,
    ],
    ['true', true, true, []],
  )
}
export async function escape(add, trigger, stop, writes) {
  const id = add ? 'W16-225' : 'W16-226'
  check(id, [await trigger.getAttribute('aria-expanded'), await stop.count(), writes], ['false', 0, []])
}
export async function frozen(page, result, event) {
  if (event !== 'delete') return
  check(
    'W16-090',
    [result.before.slice(1), result.after.slice(0, 2)],
    [
      ['本次输入', 1, 1, true],
      [false, ''],
    ],
  )
  const probe = await page.evaluate(async () => {
    const { useSessionDrafts } = await import('/src/features/composer/index.ts')
    const scope = Vue.effectScope()
    const row = { target: 'test', epoch: 'epoch', threadId: 'item' }
    const images = ['image']
    const files = [{ name: 'f', content: 'old' }]
    const drafts = scope.run(() => useSessionDrafts(() => 'owner'))
    try {
      drafts.updateDraft(row, '初稿')
      drafts.updateAttachments(row, images, files)
      const previous = [drafts.attachments(row), drafts.fileAttachments(row)]
      const saved = drafts.freeze(row)
      const read = () => [
        drafts.draft(row),
        drafts.attachments(row).length,
        drafts.fileAttachments(row).length,
      ]
      const cleared = read()
      drafts.updateDraft(row, '新稿')
      return [
        saved.images !== previous[0],
        saved.files !== previous[1],
        saved.images.length,
        saved.files.length,
        cleared,
        saved.restore(),
        read(),
      ]
    } finally {
      scope.stop()
    }
  })
  check('W16-090', probe, [true, true, 1, 1, ['', 0, 0], false, ['新稿', 0, 0]])
}
