import assert from 'node:assert/strict'
import test from 'node:test'
import { EventEmitter, once } from 'node:events'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const file = (name) => ({ name, mimeType: 'text/plain', buffer: Buffer.from('abc') })
const version = 'a'.repeat(64)
const nextVersion = 'b'.repeat(64)
const action = (page, name) => page.getByRole('button', { name, exact: true })
const attachment = (page, name) => action(page, '移除文件 ' + name)
async function choose(page, project = false) {
  if (project) await page.getByLabel('更多附件选项').click()
  const [picker] = await Promise.all([
    page.waitForEvent('filechooser'),
    action(page, project ? '上传到工程目录' : '添加附件').click(),
  ])
  return picker
}
async function select(ctx, title) {
  await ctx.sessionRow(title).locator('.thread-row').click()
  await ctx.page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
  await ctx.page.locator('.attachment-upload-toggle:enabled').waitFor()
}
async function start(ctx) {
  const { page } = ctx
  page.setDefaultTimeout(6000)
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  await select(ctx, '项目 A')
  const editor = page.getByLabel('会话消息输入')
  await editor.fill('草稿甲')
  await (await choose(page)).setFiles(file('kept.txt'))
  await attachment(page, 'kept.txt').waitFor()
  return editor
}

function post(target, thread, epoch, name, directoryVersion = version) {
  return [
    'POST',
    '/api/v2/targets/' + target + '/threads/' + thread + '/project-files?connectionEpoch=' + epoch,
    'fixture-device',
    'application/octet-stream',
    directoryVersion,
    name,
    'abc',
  ]
}

async function holdUpload(ctx, verify, firstReply) {
  const { page, commandWrites } = ctx
  const editor = await start(ctx)
  const gate = Promise.withResolvers()
  const uploads = []
  const progress = page.getByLabel('工程文件上传进度')
  await page.evaluate(() => {
    const send = XMLHttpRequest.prototype.send
    window.abortedFiles = []
    XMLHttpRequest.prototype.send = function (file) {
      if (file instanceof File) this.addEventListener('abort', () => window.abortedFiles.push(file.name))
      return send.apply(this, arguments)
    }
  })
  // WebKit omits the File body when intercepting XHR. Verify the actual
  // transmitted bytes on the fixture server before releasing the receipt.
  const events = new EventEmitter()
  await page.route('**/project-files?*', (route) => route.continue())
  ctx.assetServer.serveApi(async (route) => {
    const req = route.request(),
      headers = req.headers(),
      url = new URL(req.url())
    const name = decodeURIComponent(headers['x-rc-file-name'])
    const projectDirectoryVersion = headers['x-rc-project-directory-version']
    uploads.push([
      req.method(),
      url.pathname + url.search,
      headers['x-rc-device'],
      headers['content-type'],
      projectDirectoryVersion,
      name,
      req.postDataBuffer()?.toString(),
    ])
    events.emit('received')
    if (name === 'first.txt') {
      await gate.promise
      if (firstReply) return route.fulfill(firstReply)
    }
    return route.fulfill({ status: 201, json: { name, size: 3, projectDirectoryVersion } })
  })
  const original = post('east', 'shared', 'east-epoch', 'first.txt')
  try {
    const started = once(events, 'received', { signal: AbortSignal.timeout(6000) })
    await (await choose(page, true)).setFiles([file('first.txt'), file('never.txt')])
    await started
    await page
      .locator('.project-upload-progress')
      .getByText(/1\/2 .*first.txt/)
      .waitFor()
    await page.waitForFunction(
      () => document.querySelector('.project-upload-progress progress')?.value === 100,
    )
    assert.equal(await page.locator('.project-upload-progress small').innerText(), '正在确认')
    assert.deepEqual(uploads, [original])
    assert.equal(await editor.inputValue(), '草稿甲')
    assert.ok(await action(page, '添加附件').isDisabled())
    assert.equal(await page.getByText(/已上传到工程目录/).count(), 0)
    await verify({ editor, progress, uploads, original, release: gate.resolve })
    assert.deepEqual(commandWrites, [])
    assert.deepEqual(ctx.lifecycleWrites, [])
  } finally {
    gate.resolve()
  }
}

const detail = '工程目录已变化或不可用，请核对目录后重新选择文件。'
for (const [reason, reply, notice] of [
  ['directory changed', { status: 409, json: { code: 'PROJECT_DIRECTORY_CHANGED', detail } }, detail],
  [
    'wrong receipt version',
    { status: 201, json: { name: 'first.txt', size: 3, projectDirectoryVersion: nextVersion } },
    '上传回执不匹配，请核对目标目录。',
  ],
]) {
  test('INT-055 late H101 stops the batch without replay · ' + reason, () =>
    withWorkspaceFixture((ctx) =>
      holdUpload(
        ctx,
        async ({ editor, progress, uploads, original, release }) => {
          const { page } = ctx
          const response = page.waitForResponse('**/project-files?*')
          release()
          const received = await response
          assert.equal(received.status(), reply.status)
          assert.deepEqual(await received.json(), reply.json)
          await page.getByText('已完成 0/2，已停止 · first.txt · ' + notice, { exact: true }).waitFor()
          await progress.waitFor({ state: 'detached' })
          assert.equal(await page.getByText(/已上传到工程目录|never\.txt/).count(), 0)
          assert.ok(await attachment(page, 'kept.txt').isVisible())
          assert.equal(await editor.inputValue(), '草稿甲')
          assert.deepEqual(uploads, [original])

          // A fresh control after returning to the same chat may enable the
          // picker again. It must not retry the old selection or its next file.
          ctx.controls.controlStatusOverride = { projectDirectoryVersion: nextVersion }
          await select(ctx, '辅助项目')
          await select(ctx, '项目 A')
          assert.deepEqual(uploads, [original])
          await (await choose(page, true)).setFiles(file('again.txt'))
          await page.getByText('已上传到工程目录 · again.txt', { exact: true }).waitFor()
          assert.deepEqual(uploads, [
            original,
            post('east', 'shared', 'east-epoch', 'again.txt', nextVersion),
          ])
          assert.equal(await editor.inputValue(), '草稿甲')
          assert.ok(await attachment(page, 'kept.txt').isVisible())
        },
        reply,
      ),
    ),
  )
}

for (const [title, target, thread] of [
  ['辅助项目', 'east', 'auxiliary-id'],
  ['项目 B', 'west', 'shared'],
]) {
  test('W16-185,193,201 changing to ' + title + ' aborts the old batch and preserves each draft', () =>
    withWorkspaceFixture((ctx) =>
      holdUpload(ctx, async ({ editor, progress, uploads, original, release }) => {
        const { page } = ctx
        ctx.controls.controlStatusOverride = { projectDirectoryVersion: nextVersion }
        await select(ctx, title)
        assert.equal((await progress.count()) + (await attachment(page, 'kept.txt').count()), 0)
        assert.equal(await editor.inputValue(), '')
        assert.deepEqual(await page.evaluate(() => window.abortedFiles), ['first.txt'])
        await editor.fill('草稿乙')
        await (await choose(page)).setFiles(file('other.txt'))
        await attachment(page, 'other.txt').waitFor()
        await (await choose(page, true)).setFiles(file('current.txt'))
        await page.getByText('已上传到工程目录 · current.txt', { exact: true }).waitFor()
        release()
        await select(ctx, '项目 A')
        assert.equal(await editor.inputValue(), '草稿甲')
        assert.ok(await attachment(page, 'kept.txt').isVisible())
        assert.equal(await page.getByText(/first\.txt|never\.txt|current\.txt|other\.txt/).count(), 0)
        await select(ctx, title)
        assert.equal(await editor.inputValue(), '草稿乙')
        assert.ok(await attachment(page, 'other.txt').isVisible())
        assert.equal(await page.getByText(/first\.txt|never\.txt|kept\.txt/).count(), 0)
        assert.deepEqual(uploads, [
          original,
          post(target, thread, target + '-epoch', 'current.txt', nextVersion),
        ])
      }),
    ),
  )
}

test('W16-196 replacing the account on a live target aborts the batch and retires the old draft', () =>
  withWorkspaceFixture((ctx) =>
    holdUpload(ctx, async ({ editor, progress, uploads, original, release }) => {
      const { page, preferences, versions } = ctx
      preferences.east.scope = 'c'.repeat(64)
      versions.east.preferencesRevision = 1
      versions.east.revision++
      versions.west.epoch = 'other-west'
      ctx.publish()
      await page.waitForFunction(
        (scope) => history.state?.codexRcOpenSession?.account === scope,
        preferences.east.scope,
      )
      await page.locator('.attach-button:enabled').waitFor()
      assert.deepEqual(await page.evaluate(() => window.abortedFiles), ['first.txt'])
      assert.equal((await progress.count()) + (await attachment(page, 'kept.txt').count()), 0)
      assert.equal(await editor.inputValue(), '')
      await editor.fill('新账号草稿')
      release()
      await (await choose(page)).setFiles(file('new.txt'))
      await attachment(page, 'new.txt').waitFor()
      assert.equal(await page.getByText(/first\.txt|never\.txt|kept\.txt/).count(), 0)
      assert.deepEqual(uploads, [original])
      assert.equal(await editor.inputValue(), '新账号草稿')
    }),
  ))

test('W16-194 a replacement connection retires both upload and attachments, only an explicit recovery restores text', () =>
  withWorkspaceFixture((ctx) =>
    holdUpload(ctx, async ({ editor, progress, uploads, original, release }) => {
      const { page, versions } = ctx
      versions.east.epoch = 'east-replacement'
      ctx.publish()
      await page.waitForFunction(
        (epoch) => history.state?.codexRcOpenSession?.epoch === epoch,
        versions.east.epoch,
      )
      await page.locator('.attach-button:enabled').waitFor()
      assert.deepEqual(await page.evaluate(() => window.abortedFiles), ['first.txt'])
      assert.equal((await progress.count()) + (await attachment(page, 'kept.txt').count()), 0)
      assert.equal(await editor.inputValue(), '')
      release()
      const restore = action(page, '恢复上次草稿')
      await restore.click()
      await restore.waitFor({ state: 'detached' })
      assert.equal(await editor.inputValue(), '草稿甲')
      assert.equal(await page.getByText(/first\.txt|never\.txt|kept\.txt/).count(), 0)
      assert.equal(await attachment(page, 'kept.txt').count(), 0)
      await (await choose(page, true)).setFiles(file('replacement.txt'))
      await page.getByText('已上传到工程目录 · replacement.txt', { exact: true }).waitFor()
      assert.deepEqual(uploads, [original, post('east', 'shared', versions.east.epoch, 'replacement.txt')])
    }),
  ))

test('W16-197 signing out aborts the original upload without showing files on the next device', () =>
  withWorkspaceFixture((ctx) =>
    holdUpload(ctx, async ({ progress, uploads, original, release }) => {
      const { page, controls } = ctx
      await page.getByRole('button', { name: /用户账户菜单$/ }).click()
      await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      assert.deepEqual(await page.evaluate(() => window.abortedFiles), ['first.txt'])
      release()
      controls.secondAccount = true
      await page.getByLabel('用户名', { exact: true }).fill('fixture')
      await page.getByLabel('密码', { exact: true }).fill('synthetic-fixture')
      await action(page, '登录').click()
      await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
      assert.equal((await progress.count()) + (await attachment(page, 'kept.txt').count()), 0)
      assert.equal(await page.getByText(/first\.txt|never\.txt|kept\.txt|草稿甲/).count(), 0)
      assert.deepEqual(uploads, [original])
    }),
  ))

test('W16-197 closing the window during the first upload cannot dispatch any later item', () =>
  withWorkspaceFixture((ctx) =>
    holdUpload(ctx, async ({ uploads, original, release }) => {
      await ctx.page.close()
      release()
      assert.ok(ctx.page.isClosed())
      assert.deepEqual(uploads, [original])
    }),
  ))
