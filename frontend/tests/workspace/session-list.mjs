import assert from 'node:assert/strict'
import { loginWorkspace } from './login.mjs'

export async function runSessionList(context) {
  const {
    page,
    sessionRow,
    assertCompactFilters,
    preferences,
    versions,
    publish,
    openFullManagement,
    menu,
    deviceFilter,
    preferenceWrites,
  } = context
  await loginWorkspace(context)
  const presenceDot = (title) => sessionRow(title).locator('.session-avatar-status')
  const assertPresence = async (title, tone, dark, light) => {
    const dot = presenceDot(title)
    await sessionRow(title)
      .locator('.session-avatar-status.' + tone)
      .waitFor()
    const colors = await dot.evaluate((el) => {
      const root = document.documentElement
      const previous = root.dataset.theme
      try {
        root.dataset.theme = 'dark'
        const dark = getComputedStyle(el).backgroundColor
        root.dataset.theme = 'light'
        return [dark, getComputedStyle(el).backgroundColor]
      } finally {
        if (previous === undefined) delete root.dataset.theme
        else root.dataset.theme = previous
      }
    })
    assert.deepEqual(colors, [dark, light])
  }
  await assertPresence('项目 A', 'idle', 'rgb(86, 255, 173)', 'rgb(36, 135, 84)')
  await assertPresence('项目 B', 'waiting', 'rgb(255, 96, 116)', 'rgb(211, 50, 62)')
  await assertCompactFilters()
  const initialBanner = page.getByRole('region', { name: '待处理交互', exact: true })
  await initialBanner.getByRole('button', { name: '同意本次', exact: true }).waitFor()
  await initialBanner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
  await initialBanner.waitFor({ state: 'detached' })
  const eastPreferences = preferences.east
  preferences.east = { ...eastPreferences, scope: null, writable: false }
  versions.east.preferencesRevision = 1
  publish()
  await openFullManagement('项目 A', 'east')
  const temporaryPreferenceNotice = '会话偏好仅在本次连接中保留。'
  await menu.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
  assert.equal(
    await page
      .locator('.thread-list')
      .getByText(/仅在本次连接中保留/)
      .count(),
    0,
  )
  await menu.getByRole('button', { name: '编辑标签', exact: true }).click()
  const temporaryTagEditor = page.getByRole('dialog', { name: '管理会话标签', exact: true })
  await temporaryTagEditor.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
  assert.equal(await temporaryTagEditor.getByRole('alert').count(), 0)
  await temporaryTagEditor.getByRole('button', { name: '取消', exact: true }).click()
  await deviceFilter.selectOption('east')
  await sessionRow('项目 B').waitFor({ state: 'detached' })
  await page.getByLabel('筛选类型', { exact: true }).selectOption('status')
  assert.equal(await page.getByLabel('筛选值', { exact: true }).inputValue(), 'all')
  await sessionRow('项目 B').waitFor()
  await deviceFilter.selectOption('east')
  const batchToggle = page.locator('.group-toolbar .group-add')
  async function assertListActionRow() {
    assert.equal(await page.locator('.list-header .list-search-toggle, .list-header .scan-button').count(), 0)
    assert.ok(
      await page.locator('.group-toolbar').evaluate((toolbar) => {
        const batch = toolbar.querySelector('.group-add').getBoundingClientRect()
        const search = toolbar.querySelector('.list-search-toggle').getBoundingClientRect()
        const scan = toolbar.querySelector('.scan-button').getBoundingClientRect()
        const create = toolbar.querySelector('.list-create-toggle')?.getBoundingClientRect()
        const center = (box) => box.top + box.height / 2
        return (
          Math.abs(center(batch) - center(search)) <= 2 &&
          Math.abs(center(batch) - center(scan)) <= 2 &&
          (!create ||
            (Math.abs(center(create) - center(search)) <= 2 &&
              create.right <= search.left &&
              Math.abs(create.height - search.height) <= 1)) &&
          search.right <= scan.left &&
          scan.right <= toolbar.getBoundingClientRect().right + 1 &&
          toolbar.scrollWidth <= toolbar.clientWidth + 1
        )
      }),
    )
  }
  await assertListActionRow()
  assert.equal(await page.locator('.rail .rail-create').count(), 0)
  assert.equal(await page.locator('.group-toolbar .list-create-toggle').count(), 1)
  await page.mouse.move(0, 0)
  const batchStyle = await batchToggle.evaluate((button) => {
    const own = getComputedStyle(button)
    const sort = getComputedStyle(button.closest('.group-toolbar').querySelector('.session-sort'))
    return {
      background: own.backgroundColor,
      sortBackground: sort.backgroundColor,
      border: own.borderTopWidth,
    }
  })
  assert.notEqual(batchStyle.background, 'rgba(0, 0, 0, 0)')
  assert.equal(batchStyle.background, batchStyle.sortBackground)
  assert.equal(batchStyle.border, '1px')
  await page.getByRole('button', { name: '批量管理', exact: true }).click()
  assert.equal(await batchToggle.getAttribute('aria-pressed'), 'true')
  assert.notEqual(
    await batchToggle.evaluate((button) => getComputedStyle(button).backgroundColor),
    batchStyle.background,
  )
  await page.getByText(temporaryPreferenceNotice, { exact: true }).waitFor()
  await page.getByRole('button', { name: '关闭批量管理', exact: true }).click()
  assert.equal(await batchToggle.getAttribute('aria-pressed'), 'false')
  const sessionSort = page.getByLabel('会话排序', { exact: true })
  const initialSort = await sessionSort.inputValue()
  {
    await deviceFilter.selectOption('')
    const source = sessionRow('项目 A').locator('.thread-row')
    await sessionRow('项目 B').waitFor()
    const selectedBefore = await page.locator('.thread-entry.selected').getAttribute('data-session-key')
    await source.dragTo(sessionRow('项目 B'), { targetPosition: { x: 30, y: 45 } })
    assert.equal(preferenceWrites.length, 0)
    assert.equal(
      await page.locator('.thread-entry.selected').getAttribute('data-session-key'),
      selectedBefore,
    )
  }
  await sessionRow('项目 A').locator('.thread-row').press('ArrowDown')
  await page.getByText('手动排序仅在本次连接中保留。', { exact: true }).waitFor()
  assert.equal(await sessionSort.inputValue(), 'manual')
  assert.equal(preferenceWrites.length, 0)
  await sessionSort.selectOption(initialSort)
  preferences.east = eastPreferences
  const refreshedPreferences = page.waitForResponse((response) =>
    response.url().endsWith('/api/v2/targets/east/preferences'),
  )
  versions.east.preferencesRevision = 2
  publish()
  await refreshedPreferences
  await openFullManagement('项目 A', 'east')
  await menu.getByRole('button', { name: '编辑标签', exact: true }).waitFor()
  assert.equal(await menu.getByText(temporaryPreferenceNotice, { exact: true }).count(), 0)
  await page.keyboard.press('Escape')
  await deviceFilter.selectOption('')
  Object.assign(context, { assertPresence, initialBanner, batchToggle, assertListActionRow })
}
