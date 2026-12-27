import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const row = (entry) => entry.locator('.thread-row')
const open = (entry) => entry.locator('.row-more')
export async function expanded(mobile, toggle, group) {
  const id = await group.getAttribute('id')
  check(
    mobile ? 'W09-062' : 'W09-061',
    [
      await toggle.getAttribute('aria-controls'),
      await toggle.getAttribute('aria-expanded'),
      await group.isVisible(),
    ],
    [id, 'true', true],
  )
}
export async function closed(mobile, toggle, group) {
  check(
    mobile ? 'W09-064' : 'W09-063',
    [
      await toggle.getAttribute('aria-controls'),
      await toggle.getAttribute('aria-expanded'),
      await group.count(),
    ],
    [null, 'false', 0],
  )
}
export async function same(mobile, p, row, group) {
  check(
    mobile ? 'W09-070' : 'W09-069',
    [
      await group.count(),
      await row.getAttribute('aria-current'),
      await p.locator('.workspace.mobile-chat').count(),
    ],
    [0, null, 0],
  )
}
export async function pinned(mobile, pin, entry) {
  const [add, remove] = mobile ? ['W09-130', 'W09-131'] : ['W09-075', 'W09-076']
  check(
    pin ? add : remove,
    [
      await row(entry).getAttribute('title'),
      await open(entry).getAttribute('aria-expanded'),
      await entry.evaluate((el) => el.classList.contains('pinned')),
    ],
    [pin ? '已置顶' : null, 'false', pin],
  )
}

const quick = async (row, toggle, writes, orders) => [
  await toggle.getAttribute('aria-expanded'),
  await row.getAttribute('aria-current'),
  writes.length,
  orders.length,
]
export async function blocked(direction, ...args) {
  check(direction === 'up' ? 'W09-136' : 'W09-137', await quick(...args), ['true', null, 0, 0])
}
export async function keyboard(key, ...args) {
  check(key === 'Enter' ? 'W09-138' : 'W09-139', await quick(...args), ['false', null, 0, 0])
}

const paint = (entry) =>
  entry.evaluate((el) =>
    [el, el.querySelector('.thread-row')].map((node) => {
      const style = getComputedStyle(node)
      return [
        style.backgroundColor,
        style.borderColor,
        style.boxShadow,
        getComputedStyle(node, '::before').content,
      ]
    }),
  )

export async function choose(page, mobile, sessionRow) {
  const activate = (control) => (mobile ? control.tap() : control.click())
  const a = sessionRow('项目 A')
  const b = sessionRow('项目 B')
  const mute = mobile ? ['W09-086', 'W09-087'] : ['W09-084', 'W09-085']
  for (const enabled of [true, false]) {
    await activate(open(a))
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.request().method() === 'PUT' && r.url().endsWith('/appearance')),
      activate(button(a, enabled ? '勿扰' : '取消勿扰')),
    ])
    const marker = a.getByLabel('已勿扰')
    await marker.waitFor({ state: enabled ? 'visible' : 'detached' })
    const saved = response.request().postDataJSON().settings.mutedSessions
    check(
      mute[Number(!enabled)],
      [
        saved,
        await marker.count(),
        await b.getByLabel('已勿扰').count(),
        await row(a).getAttribute('aria-current'),
      ],
      [enabled ? [{ target: 'east', threadId: 'shared' }] : [], Number(enabled), 0, null],
    )
  }
  await activate(open(a))
  await Promise.all([
    page.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().endsWith('/east/preferences')),
    activate(button(a, '置顶')),
  ])
  await a.getByTitle('已置顶').waitFor()
  if (!mobile) await page.mouse.move(0, 0)
  const pin = await paint(a)
  const plain = await paint(b)
  const clicks = mobile ? ['tap', 'tap'] : ['click', 'Enter', 'Space']
  for (const [index, method] of clicks.entries()) {
    const entry = index === 1 ? a : b
    const title = index === 1 ? '项目 A' : '项目 B'
    const control = row(entry)
    if (method === 'Enter' || method === 'Space') await control.press(method)
    else await activate(control)
    const item = page.getByText(title + ' 最近消息', { exact: true })
    await item.waitFor()
    const selected = await control.getAttribute('aria-current')
    const count = await page.locator('.thread-row[aria-current=true]').count()
    if (!mobile) {
      const id = { click: 'W08-071', Enter: 'W08-073', Space: 'W08-074' }[method]
      check(
        id,
        [
          selected,
          count,
          await item.isVisible(),
          await page.getByRole('heading', { name: title, exact: true }).isVisible(),
        ],
        ['true', 1, true, true],
      )
      await page.mouse.move(0, 0)
    } else {
      await page.getByTitle('返回会话列表', { exact: true }).tap()
      await control.waitFor()
    }
    const ids = mobile ? ['W08-132', 'W08-133'] : ['W08-130', 'W08-131']
    const pinned = index === 1
    check(
      ids[Number(pinned)],
      [selected, count, pin[0][0] !== plain[0][0], await paint(entry)],
      ['true', 1, true, pinned ? pin : plain],
    )
  }
}
