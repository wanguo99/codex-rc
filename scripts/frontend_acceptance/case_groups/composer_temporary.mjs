import { check } from './check.mjs'

const observed = new WeakMap()
export function observe(page) {
  const calls = []
  observed.set(page, calls)
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/api/v2/prompts') calls.push(request.method())
  })
}
export async function saved(page, panel) {
  check(
    'W15-136',
    [
      await panel.getByText(/仅本次登录保留/).isVisible(),
      await page.evaluate(() => window.props.templates),
      await panel.getByText('本地新增', { exact: true }).isVisible(),
      observed.get(page),
    ],
    [true, ['  ', '合成', '本地新增'], true, []],
  )
}
