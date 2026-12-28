// Inspect the declarations and actual assets in an empty browser profile.
// Do not request an OS install or use any service worker caches.
import { auth, origin, button, fixture, pair, check } from './registry_fixture.mjs'
async function run(page, writes) {
  const [entry, session] = await Promise.all([page.goto(origin), page.waitForResponse(auth + 'session')])
  await button(page, '登录').waitFor()
  const html = await entry.text()
  const result = await page.evaluate(async () => {
    const read = (path) => fetch(path, { credentials: 'omit', cache: 'no-store', redirect: 'error' })
    const link = document.querySelector('link[rel=manifest]')
    const apple = document.querySelector('link[rel=apple-touch-icon]')
    const response = await read(link.href)
    const manifest = await response.json()
    const png = []
    for (const size of [192, 512]) {
      const icon = await read('/icons/icon-' + size + '.png')
      const image = await createImageBitmap(await icon.blob())
      png.push(
        icon.ok &&
          icon.headers.get('content-type') === 'image/png' &&
          image.width === size &&
          image.height === size,
      )
      image.close()
    }
    const vector = await read('/icons/icon.svg')
    const svg = new DOMParser().parseFromString(await vector.text(), 'image/svg+xml')
    const unavailable = await read('/icons/missing-fixture.png')
    return {
      relative: link.getAttribute('href'),
      loaded: response.ok,
      url: response.url,
      manifest,
      type: response.headers.get('content-type')?.split(';')[0],
      png,
      apple: apple?.href,
      svg:
        vector.ok &&
        vector.headers.get('content-type')?.startsWith('image/svg+xml') &&
        svg.documentElement.localName === 'svg',
      missing: unavailable.status,
    }
  })
  const m = result.manifest
  const icons = m.icons
  check(
    'W24-341',
    result.relative === './manifest.webmanifest' &&
      result.loaded &&
      result.url === origin + '/manifest.webmanifest' &&
      result.type === 'application/manifest+json' &&
      m.name === 'Codex RC' &&
      m.short_name === 'Codex RC',
    '从页面相对链接读取真实清单，核对地址、媒体类型和双名称',
  )
  check(
    'W24-342',
    entry.ok() &&
      entry.url() === origin + '/' &&
      m.id === '/' &&
      m.start_url === '/' &&
      m.scope === '/' &&
      m.display === 'standalone' &&
      session.ok() &&
      !(await session.json()).authenticated &&
      page.url() === origin + '/login' &&
      !(await page.locator('.workspace').count()),
    '清单声明根路径独立窗口，实际根入口仍检查身份并显示登录，未测试系统安装界面',
  )
  check(
    'W24-343',
    m.background_color === '#03070d' &&
      m.theme_color === '#030a11' &&
      html.includes('data-theme="dark"') &&
      html.includes('name="theme-color" content="#030a11"') &&
      html.includes('name="color-scheme" content="dark"'),
    '真实入口 HTML 和清单声明深色启动背景与主题色',
  )
  for (const [index, size] of [192, 512].entries()) {
    const row = icons.find((i) => i.src === '/icons/icon-' + size + '.png')
    check(
      index ? 'W24-345' : 'W24-344',
      result.png[index] &&
        row.type === 'image/png' &&
        row.purpose === (index ? 'any maskable' : 'any') &&
        row.sizes === size + 'x' + size,
      '解码 ' + size + ' 像素 PNG，核对实际宽高、用途和媒体类型',
    )
  }
  check(
    'W24-346',
    result.apple === origin + '/icons/icon-192.png' && result.png[0],
    'Apple 主屏声明引用可解码的 192 像素普通图标，未执行系统添加',
  )
  check(
    'W24-347',
    result.svg &&
      result.missing === 404 &&
      icons.length === 2 &&
      icons.every((i) => i.type === 'image/png') &&
      writes.length === 0,
    '独立 SVG 路由返回可解析图标，清单只有两张 PNG，未知图标返回 404，全程无写请求',
  )
}
await pair(async () => {
  for (const touch of [false, true]) await fixture(touch, run)
})
