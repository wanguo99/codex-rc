"""Read extra 403 state and distinguish an already-detached menu from a failed binding reset."""

from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

import receipt_guard_run as runner
from batch import require
from receipt_guard_probe import once
from receipt_guard_run import sources as baseline
from scripts.build.common import digest

# Only after the original cleared/refused values have been evaluated. These reads
# add time before the next action, so keep this run separate from the baseline.
DENIAL = """  const preview = message(page, a)
  diagnostic.control = {
    hiddenMarker: !(await marked()),
    errorVisible: await alert.filter({ hasText: '合成控制读取失败' }).isVisible(),
    bubbleInDOM: (await preview.count()) > 0,
    bubbleVisible: await preview.first().isVisible(),
    unknownInDOM: (await preview.locator('.message-delivery[data-state="unknown"]').count()) > 0,
  }
"""
REFUSAL = """  diagnostic.rejection = {
    failureVisible: await alert.filter({ hasText: '操作未执行。' }).isVisible(),
    bubbleInDOM: (await preview.count()) > 0,
    bubbleVisible: await preview.first().isVisible(),
    unknownInDOM: (await preview.locator('.message-delivery[data-state="unknown"]').count()) > 0,
    draft: (await editor(page).inputValue()) === a.text + ' draft',
  }
"""
# Keep the original waits for configuration and the old terminal to retire. Allow
# the original dialog node to be detached before a human could manually close it.
DISMISS = """  trace.automatic = await originalMenu.evaluate((el) => !el.isConnected)
  if (!trace.automatic) await activate(button(dialog, '关闭会话管理'))
  await page.getByRole('dialog', { name: '会话管理', exact: true, includeHidden: true })
    .waitFor({ state: 'detached' })
  trace.detached = await originalMenu.evaluate((el) => !el.isConnected)
  assert.ok(trace.detached)
"""


def observations(drivers):
    receipt = drivers["receipt_publication_pair.mjs"].decode()
    start = "  await manual({ state: 'rejected' })\n"
    receipt = once(receipt, start, DENIAL + start)
    anchor = "  if (narrow) await activate(button(page, '返回会话列表'))\n  await activate(b.row.locator('.thread-row'))"
    receipt = once(receipt, anchor, REFUSAL + anchor)
    binding = drivers["terminal_binding_pair.mjs"].decode()
    anchor = "  let changed = 0,"
    binding = once(
        binding,
        anchor,
        "  const originalMenu = await dialog.elementHandle()\n  assert.ok(originalMenu)\n" + anchor,
    )
    prefix, _, rest = binding.partition("  try {\n    await activate(button(dialog, '关闭会话管理'))")
    marker = "  trace.steps.push('dismissed')"
    caught, _, suffix = rest.partition(marker)
    require("throw error" in caught and suffix, "Unexpected menu guard")
    binding = prefix + DISMISS + marker + suffix
    return {
        "receipt_publication_pair.mjs": receipt.encode(),
        "terminal_binding_pair.mjs": binding.encode(),
    }


def sources(number, group, matrix, diagnostic):
    require(diagnostic is True, "Details require the diagnostic mode")
    version, target, build, binding, drivers = baseline(number, group, matrix, diagnostic)
    for name, body in observations(drivers).items():
        binding["copies"][name] = sha256(body).hexdigest()
        drivers[name] = body
    binding["tools"][Path(__file__).name] = digest(Path(__file__))
    return version, target, build, binding, drivers


if __name__ == "__main__":
    # Inject only the reviewed source selection into the same single-runner CLI.
    with patch.object(runner, "sources", sources):
        sys.exit(runner.main())
