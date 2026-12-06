import assert from 'node:assert/strict'

// Checking only the outer rectangles misses native buttons vertically centering
// their text while spans use top padding. Measure each first text baseline.
export async function assertStatusTextAlignment(bar) {
  const baselines = await bar.evaluate((el) =>
    [...el.querySelectorAll('.status-row .status-control')]
      .filter((cell) => cell.getClientRects().length)
      .map((cell) => {
        const marker = document.createElement('span')
        marker.style.cssText =
          'display:inline-block;width:0;height:0;padding:0;margin:0;border:0;vertical-align:baseline'
        cell.prepend(marker)
        const rect = cell.getBoundingClientRect()
        const offset = marker.getBoundingClientRect().top - rect.top
        marker.remove()
        return { name: cell.className, offset }
      }),
  )
  assert.ok(baselines.length >= 2, 'Expected visible status text controls')
  const offsets = baselines.map((cell) => cell.offset)
  assert.ok(
    Math.max(...offsets) - Math.min(...offsets) <= 0.75,
    'Status text must share a baseline: ' + JSON.stringify(baselines),
  )
}
