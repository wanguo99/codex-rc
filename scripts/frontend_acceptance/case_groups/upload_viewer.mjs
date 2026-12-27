import { check } from './check.mjs'

const active = (loc) => loc.evaluate((el) => el === document.activeElement)
export async function opened(method, history, panel, photo, closer) {
  if (history && method === 'click') return
  const id = history
    ? { Enter: 'W16-121', Space: 'W16-122' }[method]
    : { click: 'W16-115', Enter: 'W16-117', Space: 'W16-118' }[method]
  check(
    id,
    [
      await panel.isVisible(),
      await active(closer),
      await photo.getAttribute('alt'),
      await photo.getAttribute('draggable'),
    ],
    [true, true, history ? '会话图片大图' : '待发送图片大图', 'false'],
  )
}
export async function dismissed(dismiss, panel, origin) {
  if (dismiss === 'Escape') return
  const id = { button: 'W16-128', backdrop: 'W16-130' }[dismiss]
  check(id, [await panel.count(), await origin.isVisible(), await active(origin)], [0, true, true])
}
export async function inside(panel, photo) {
  check('W16-132', [await panel.isVisible(), await photo.isVisible()], [true, true])
}
export async function crossed(panel, photo) {
  check('W16-133', [await panel.isVisible(), await photo.isVisible()], [true, true])
}
export async function plus(sizes, reset, plus, geom) {
  check('W16-135', [sizes, geom, await plus.isDisabled()], [[150, 225, 338, 506, 759, 800], [8, 0, 0], true])
  check(
    'W16-137',
    [await reset.innerText(), await reset.getAttribute('aria-label'), await reset.getAttribute('title')],
    ['800%', '重置缩放', '重置缩放'],
  )
}
export async function minus(reset, [scale, x, y]) {
  check('W16-136', [await reset.innerText(), Math.abs(scale - 8 / 1.5) < 0.001, x, y], ['533%', true, 0, 0])
}
export async function wheel(mode, unit, scale, x, y, stage) {
  const id = ['W16-142', 'W16-143', 'W16-144'][mode]
  const units = [1, 16, await stage.evaluate((el) => el.clientHeight)]
  check(id, [unit, Math.abs(scale - Math.E) < 0.001], [units[mode], true])
  check('W16-140', [Math.abs(x + 30 * (scale - 1)) < 1, Math.abs(y - 20 * (scale - 1)) < 1], [true, true])
}
// The first finger moves by 100px while the second is stationary.
// At 2x the requested 50px midpoint shift may already hit the vertical
// boundary. Only the unclamped part remains when the fingers recenter.
async function residual(stage, photo) {
  const bound = Math.max(
    0,
    (await photo.evaluate((el) => el.offsetHeight)) - (await stage.boundingBox()).height / 2,
  )
  return Math.max(0, 50 - bound)
}
export async function spread([scale, x, y], stage, photo) {
  check('W16-148', [scale, x, Math.abs(y - 1.5 * (await residual(stage, photo))) < 1], [3, 0, true])
}
export async function pinch([scale, x, y], stage, photo) {
  check('W16-149', Math.abs(scale - 2.4) < 0.01, true)
  check(
    'W16-150',
    [Math.abs(x - 30) < 1, Math.abs(y - 1.2 * (await residual(stage, photo))) < 1],
    [true, true],
  )
}
export function pan(dx, dy, image, box) {
  check(
    'W16-147',
    [Math.abs(dx - (image.width - box.width) / 2) < 1, Math.abs(dy - (image.height - box.height) / 2) < 1],
    [true, true],
  )
}
export function release(kind, geom) {
  const id = { pointerup: 'W16-151', pointercancel: 'W16-152', lostpointercapture: 'W16-153' }[kind]
  check(id, geom, [1.5, 0, 0])
}
const centered = (box, photo) => [
  Math.abs(photo.x + photo.width / 2 - box.x - box.width / 2) < 1,
  Math.abs(photo.y + photo.height / 2 - box.y - box.height / 2) < 1,
  photo.width <= box.width && photo.height <= box.height,
]
export async function touch(page, panel, stage, photo, plus, geom) {
  check('W16-120', [await panel.isVisible(), await photo.getAttribute('alt')], [true, '会话图片大图'])
  const box = await stage.boundingBox()
  const picture = await photo.boundingBox()
  check(
    'W16-125',
    [
      centered(box, picture),
      await panel.evaluate((el) => [
        el.offsetWidth === innerWidth,
        el.offsetHeight === innerHeight,
        getComputedStyle(el).userSelect,
      ]),
      await photo.getAttribute('draggable'),
    ],
    [[true, true, true], [true, true, 'none'], 'false'],
  )
  await plus.tap()
  const before = await geom()
  await stage.evaluate((el) => {
    el.style.width = '90%'
  })
  await page.waitForFunction(
    () => document.querySelector('.image-viewer .percent')?.textContent.trim() === '100%',
  )
  check(
    'W16-126',
    [before, await geom(), (await stage.boundingBox()).width < box.width],
    [[1.5, 0, 0], [1, 0, 0], true],
  )
  await stage.evaluate(async (el) => {
    el.style.width = ''
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  })
}
export async function landscape(page, box, photo, geom) {
  const { width, height } = page.viewportSize()
  check('W16-127', [width > height, geom, centered(box, photo)], [true, [1, 0, 0], [true, true, true]])
}

export function deferred(count) {
  check('W16-123', count, 0)
}
export async function loaded(reader, count, images) {
  check(
    'W16-123',
    [
      count > 0,
      (await reader.locator('img').getAttribute('src')) === images.at(-1),
      await reader.isVisible(),
    ],
    [true, true, true],
  )
}
export async function live(bubble, preview, reads, writes) {
  check(
    'W16-095',
    [(await bubble.textContent()).trim(), await preview.isVisible(), reads, writes],
    [
      '[image]\n实时附件\n[image]尾注',
      true,
      [{ turnId: 'turn', images: 'true', archived: 'false', offset: '0' }],
      [],
    ],
  )
}
export async function history(bubble, thumbs, retry) {
  check('W16-094', [(await bubble.textContent()).trim(), await retry.count()], ['正文\n[image]', 0])
  check(
    'W16-096',
    [
      await thumbs.count(),
      await bubble.locator('.attachment-controls').count(),
      await bubble.locator('.attachment-preview').evaluate((el) => getComputedStyle(el).flexWrap),
    ],
    [2, 0, 'wrap'],
  )
}
export async function partial(page, thumbs, retry) {
  check(
    'W16-102',
    [
      await thumbs.count(),
      (await thumbs.first().locator('img').getAttribute('src')).startsWith('data:image/jpeg;base64,'),
      await retry.isEnabled(),
      await page.evaluate(() => window.reads.length),
    ],
    [1, true, true, 1],
  )
}
export async function client(page) {
  check(
    'W16-105',
    await page.evaluate(() => [window.props.item.clientId, window.reads.map((row) => row.signal.aborted)]),
    ['other', [true, false]],
  )
}
export async function positions(page, thumbs, retry) {
  check(
    'W16-106',
    [
      await page.evaluate(() => [
        window.props.item.imageLines,
        window.reads.map((row) => row.signal.aborted),
      ]),
      await thumbs.count(),
      await retry.count(),
    ],
    [[[3], [true, true, false]], 0, 0],
  )
}
export async function echo(page, data) {
  check(
    'W16-109',
    [data[2][0], data[3][0], data[4][0]],
    [
      ['second', 5],
      ['second', 0],
      ['third', 0],
    ],
  )
  const visibility = await page.evaluate(async () => {
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const selection = { target: 'target', epoch: 'current', threadId: 'thread' }
    const reader = {
      selected: Vue.ref(selection),
      transcript: Vue.ref({ turns: [] }),
      chat: Vue.ref(null),
      historyRead: Vue.ref(true),
      inputVerified: Vue.ref(true),
    }
    const archived = Vue.ref(false)
    const scope = Vue.effectScope()
    const m = scope.run(() => useOutgoingMessages(reader, archived))
    const images = () => m.visibleBubbles.value.map((row) => [row.operationId, row.images?.length ?? 0])
    try {
      m.previewMessage(selection, '[image]', {
        textOnly: false,
        message: { kind: 'message', images: ['a'] },
      }).submitted('original', null)
      reader.transcript.value = {
        turns: [
          {
            id: 'turn',
            items: [
              { id: 'item', type: 'userMessage', text: '[image]', imageLines: [0], clientId: 'original' },
            ],
          },
        ],
      }
      await Vue.nextTick()
      const prior = images()
      archived.value = true
      const hidden = images()
      archived.value = false
      await Vue.nextTick()
      return [prior, hidden, images(), m.visibleOutgoing.value.length]
    } finally {
      scope.stop()
    }
  })
  check('W16-114', visibility, [[['original', 1]], [], [], 0])
}
