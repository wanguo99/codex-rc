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
