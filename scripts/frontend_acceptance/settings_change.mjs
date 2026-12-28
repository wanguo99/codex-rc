// Set the synthetic pending state on the next control read after a real
// activation. Otherwise an unrelated background poll can disable the button
// before the click and the test never reaches the command preflight.
export async function changeOnApply(page, trigger, controls, state) {
  await trigger.evaluate((node) => {
    window.settingsApplied = false
    node.addEventListener('click', () => (window.settingsApplied = true), { capture: true, once: true })
  })
  await page.route('**/targets/east/threads/shared/control', async (route) => {
    if (route.request().method() === 'GET' && (await page.evaluate(() => window.settingsApplied)))
      controls.controlStatusOverride = state
    await route.fallback()
  })
}
