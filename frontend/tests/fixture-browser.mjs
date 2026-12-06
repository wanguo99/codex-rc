import assert from 'node:assert/strict'
import { chromium, firefox, webkit } from 'playwright'

export const engine = process.env.PLAYWRIGHT_BROWSER || 'chromium'

export function launchFixtureBrowser() {
  const browserType = { chromium, firefox, webkit }[engine]
  assert.ok(browserType, 'Unknown Playwright browser engine')
  const executablePath =
    process.env.PLAYWRIGHT_BROWSER_EXECUTABLE ||
    (engine === 'chromium' ? process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE : undefined)
  // This fixture is strictly loopback. Firefox/WebKit may otherwise inherit a
  // development HTTP proxy that cannot reach the dynamically allocated port.
  const env = { ...process.env }
  for (const key of ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'])
    delete env[key]
  env.NO_PROXY = env.no_proxy = '127.0.0.1,localhost,::1'
  return browserType.launch({
    headless: true,
    env,
    ...(engine === 'firefox' ? { firefoxUserPrefs: { 'network.proxy.type': 0 } } : {}),
    ...(executablePath ? { executablePath } : {}),
  })
}

// Drive the touch pointer lifecycle without a real device. The caller supplies
// a visible row; vertical intent and ghost-click suppression can be tested too.
export async function swipeThreadRow(row, dx = -125, dy = 0) {
  await row.scrollIntoViewIfNeeded()
  const bounds = await row.boundingBox()
  assert.ok(bounds)
  const x = bounds.x + Math.min(bounds.width - 10, 160),
    y = bounds.y + bounds.height / 2
  const pointer = { pointerId: 41, pointerType: 'touch', isPrimary: true, button: 0, buttons: 1 }
  await row.dispatchEvent('pointerdown', { ...pointer, clientX: x, clientY: y })
  await row.dispatchEvent('pointermove', { ...pointer, clientX: x + dx, clientY: y + dy })
  await row.dispatchEvent('pointerup', { ...pointer, buttons: 0, clientX: x + dx, clientY: y + dy })
}
