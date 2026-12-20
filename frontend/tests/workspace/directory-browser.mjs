import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function assertDirectoryCreation({ windows }) {
  const root = { name: windows ? 'D:\\' : '/', token: 'node-root' }
  const roots = windows ? [{ name: '此电脑', token: 'node-drives' }, root] : [root]
  const home = { name: 'fixture', token: 'node-home' }
  const hidden = { name: '.config', token: 'node-hidden' }
  const first = { name: '前页目录', token: 'node-other' }
  const project = { name: '未使用的 Project ' + 'x'.repeat(48), token: 'node-project' }
  const homePath = root.name + home.name
  const cwd = homePath + (windows ? '\\' : '/') + project.name
  const creationDirectory = { cwd, directoryToken: 'selection-project' }
  function treePage(directory, cursor) {
    if (directory === root.token)
      return { cwd: root.name, breadcrumbs: roots, items: [hidden], selectionToken: null, nextCursor: null }
    if (directory === project.token)
      return {
        cwd,
        breadcrumbs: [...roots, home, project],
        items: [],
        selectionToken: creationDirectory.directoryToken,
        nextCursor: null,
      }
    assert.ok(directory === null || directory === home.token)
    return {
      cwd: homePath,
      breadcrumbs: [...roots, home],
      items: cursor ? [project, { name: '.cache', token: 'node-cache' }] : [first, hidden],
      selectionToken: 'selection-home',
      nextCursor: cursor ? null : 'next-page',
    }
  }
  await withWorkspaceFixture(
    async (context) => {
      const { page, controls, versions, publish, lifecycleWrites, commandWrites } = context
      if (windows) controls.windowsDirectory = root.name
      await loginWorkspace(context)
      // Simulate a new environment with no recent session directories.
      if (windows)
        await page.route('**/targets/west/directories', (route) =>
          route.fulfill({
            json: { targetId: 'west', epoch: versions.west.epoch, paths: [], nextCursor: null },
          }),
        )
      const reads = []
      let stale = false
      await page.route('**/targets/west/directory-tree', (route) => {
        const request = route.request()
        assert.equal(request.method(), 'POST')
        const body = request.postDataJSON()
        assert.equal(body.connectionEpoch, versions.west.epoch)
        const { directory = null, cursor = null } = body
        reads.push([directory, cursor])
        return route.fulfill({
          json: {
            targetId: 'west',
            epoch: stale ? 'old-epoch' : versions.west.epoch,
            ...treePage(directory, cursor),
          },
        })
      })
      const activeTab = page.getByRole('button', { name: '活跃会话', exact: true })
      await activeTab.click()
      await page.getByRole('button', { name: '新建会话', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: /^(新建会话|选择工作目录)$/ })
      const target = dialog.getByLabel('新建会话连接')
      const button = (name) => dialog.getByRole('button', { name, exact: true })
      const toggle = dialog.getByRole('checkbox', { name: '显示隐藏目录' })
      const mkdir = button('新建目录')
      const create = button('选择此目录')
      const selected = dialog.getByLabel('已选工作目录')
      const recent = dialog.getByRole('radio', { name: /west-project/ })
      async function selectHome() {
        await button('浏览目录').click()
        await button(first.name).waitFor()

        await selected.waitFor()
      }
      async function openProject() {
        await button('加载更多目录').click()
        await button(project.name).waitFor()
        assert.equal(await button(first.name).isVisible(), true)
        assert.equal(await button('.cache').count(), 0)
        await toggle.check()
        await button('.cache').waitFor()
        await button(hidden.name).waitFor()
        await toggle.uncheck()
        await button(project.name).click()
        await dialog.getByLabel('当前目录').filter({ hasText: project.name }).waitFor()
      }
      await target.selectOption('west')
      await button('工作目录').click()
      if (windows) await dialog.getByText(/暂无常用目录/).waitFor()
      else {
        await recent.check()
        assert.equal(await create.isEnabled(), true)
      }
      assert.equal(reads.length, 0)
      await button('浏览目录').click()
      await button(first.name).waitFor()
      assert.equal(await toggle.isChecked(), false)
      assert.equal(await button(hidden.name).count(), 0)
      await toggle.check()
      await button(hidden.name).waitFor()
      await toggle.uncheck()
      assert.equal(await button(hidden.name).count(), 0)
      assert.equal(reads.length, 1)
      assert.equal(await dialog.getByLabel('当前目录').innerText(), homePath)
      assert.equal(await create.isEnabled(), true)
      if (!windows) {
        await selected.waitFor()
        await button('返回上级目录').click()
        await dialog.getByLabel('当前目录').filter({ hasText: /^\/$/ }).waitFor()
        await dialog.getByText('当前仅有隐藏目录。').waitFor()
        await toggle.check()
        await button(hidden.name).waitFor()
        assert.equal(await mkdir.isEnabled(), false)
        assert.equal(await create.isEnabled(), false)
        await button('返回常用目录').click()
        await recent.waitFor()
        assert.equal(await create.isEnabled(), false)
        await selectHome()
        assert.equal(await toggle.isChecked(), false)
        // Hold a completed page at the fetch boundary, even if the UI aborts the
        // request later. Deliver it only after a new selection is visible.
        async function delayPage(failure) {
          await page.evaluate((failure) => {
            const original = window.fetch
            window.fetch = async (...args) => {
              if (!String(args[0]).endsWith('/directory-tree')) return original(...args)
              window.fetch = original
              const response = await original(...args)
              const body = await response.text()
              await new Promise((resolve) => {
                window.releaseDirectory = resolve
              })
              delete window.releaseDirectory
              return new Response(body, { status: failure ? 503 : 200 })
            }
          }, failure)
          await button('加载更多目录').click()
          await page.waitForFunction(() => !!window.releaseDirectory)
        }
        async function releasePage() {
          await page.evaluate(() => {
            window.releaseDirectory()
            return new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
          })
          assert.equal(await button(project.name).count(), 0)
          assert.equal(await button('重试').count(), 0)
        }
        await create.click()
        await button('工作目录').click()
        await selectHome()
        await delayPage(true)
        await page.keyboard.press('Escape')
        await target.selectOption('east')
        await button('工作目录').click()
        await dialog.getByRole('radio', { name: /east-project/ }).waitFor()
        await releasePage()
        assert.equal(await selected.count(), 0)
        assert.equal(await create.isEnabled(), false)

        await page.keyboard.press('Escape')
        await target.selectOption('west')
        await button('工作目录').click()
        await selectHome()
        await delayPage(false)
        versions.west = { ...versions.west, epoch: 'replacement-epoch' }
        publish()
        await selected.waitFor({ state: 'detached' })
        await recent.waitFor()
        assert.equal(await create.isEnabled(), false)
        stale = true
        await button('浏览目录').click()
        await button('重试').waitFor()
        assert.equal(await button(first.name).count(), 0)
        stale = false
        await button('重试').click()
        await button(first.name).waitFor()
        await releasePage()
        assert.equal(await selected.innerText(), homePath)
      }
      let writes = 0
      await page.route('**/targets/west/directories', (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        writes++
        assert.deepEqual(route.request().postDataJSON(), {
          connectionEpoch: versions.west.epoch,
          parent: home.token,
          name: project.name,
        })
        if (windows) return route.abort()
        return route.fulfill({
          status: 201,
          json: { targetId: 'west', epoch: versions.west.epoch, ...treePage(project.token, null) },
        })
      })
      await mkdir.click()
      assert.equal(await create.isEnabled(), false)
      await button('取消').click()
      assert.equal(await selected.innerText(), homePath)
      await openProject()
      await button('返回上级目录').click()
      await button(first.name).waitFor()
      await openProject()
      assert.deepEqual(reads.slice(-6), [
        [null, null],
        [null, 'next-page'],
        [project.token, null],
        [home.token, null],
        [home.token, 'next-page'],
        [project.token, null],
      ])

      assert.equal(await selected.innerText(), cwd)
      assert.equal(
        await dialog.evaluate((element) =>
          [element, element.querySelector('.dialog-body'), element.querySelector('footer')].every((item) => {
            const bounds = item.getBoundingClientRect()
            return (
              bounds.left >= 0 &&
              bounds.right <= innerWidth &&
              bounds.bottom <= innerHeight + 1 &&
              item.scrollWidth <= item.clientWidth + 1
            )
          }),
        ),
        true,
      )
      await button('返回上级目录').click()
      await button(first.name).waitFor()
      await mkdir.click()
      const input = dialog.getByLabel('目录名称')
      await input.fill(project.name)
      await input.press('Enter')
      if (windows) {
        await dialog.getByText(/请核对父目录/).waitFor()
        await button(first.name).waitFor()
        assert.deepEqual(reads.at(-1), [home.token, null])
        assert.equal(await input.count(), 0)
        await openProject()
      }
      await selected.filter({ hasText: project.name }).waitFor()
      assert.equal(await selected.innerText(), cwd)
      assert.equal(writes, 1)
      assert.equal(lifecycleWrites.length, 0)
      await create.click()
      assert.equal(lifecycleWrites.length, 0)
      assert.ok((await button('工作目录').innerText()).includes(cwd))
      const name = dialog.getByLabel('会话名（可选）')
      await name.fill('表单暂存')
      await button('工作目录').click()
      if (windows) await page.goBack()
      else await page.keyboard.press('Escape')
      await button('创建会话').waitFor()
      assert.ok(await button('工作目录').evaluate((el) => document.activeElement === el))
      assert.ok((await button('工作目录').innerText()).includes(cwd))
      assert.equal(writes, 1)
      assert.equal(await name.inputValue(), '表单暂存')
      await name.fill('')
      await button('创建会话').click()
      await page.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
      if (windows) await page.getByRole('button', { name: '返回会话列表', exact: true }).click()
      assert.equal(await activeTab.getAttribute('aria-pressed'), 'true')
      await context.sessionRow('空白会话 1').waitFor()
      assert.equal(lifecycleWrites.length, 1)
      assert.equal(commandWrites.length, 0)
    },
    {
      creationDirectory,
      ...(windows ? { viewport: { width: 375, height: 667 }, hasTouch: true } : {}),
    },
  )
}
