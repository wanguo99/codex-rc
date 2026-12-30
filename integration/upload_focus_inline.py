"""Correct the probe's inline filename budget without changing a limit, timing or assertion."""

from hashlib import sha256
from pathlib import Path

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import upload_focus as base
import upload_focus_dialog as initial

LANE = "inline"


def projected():
    replace = base.lab.extra.replace
    output = {}
    for name, body in initial.projected().items():
        # The name and content both count. 3 + 2 fits the same fixture's exact budget of 5.
        text = replace(body.decode(), "name: 'kept.txt'", "name: 'a.b'")
        # Record potential loss of the initiating button before the modal is mounted.
        text = replace(
            text,
            "  await picker.setFiles(items)",
            """  await trigger.evaluate((node) => {
    const evidence = window.initiator = { disabledBefore: false, blurredDisabled: false,
      mounted: false, triggerAtMount: false, bodyAtMount: false }
    node.addEventListener('blur', () => {
      if (!evidence.mounted && node.disabled) evidence.blurredDisabled = true
    })
    const observer = new MutationObserver(() => {
      if (node.disabled) evidence.disabledBefore = true
      if (!document.querySelector('[role="dialog"][aria-label="附件超限"]')) return
      evidence.mounted = true
      evidence.triggerAtMount = document.activeElement === node
      evidence.bodyAtMount = document.activeElement === document.body
      observer.disconnect()
    })
    observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['disabled'] })
  })
  await picker.setFiles(items)""",
        )
        text = replace(
            text,
            "    if (changed && report.launchedFocused) assert.ok(report.restored)",
            """    Object.assign(report, await page.evaluate(() => ({
      ...window.initiator, bodyAfter: document.activeElement === document.body,
    })))""",
        )
        # Keep the original trigger assertion and still observe the draft and ordinary attachments on a miss.
        text = replace(
            text,
            "    report.complete = true",
            """    if (changed && report.launchedFocused) assert.ok(report.restored)
    report.complete = true""",
        )
        output[name] = text.encode()
    return output


def fingerprints():
    return dict(
        **initial.fingerprints(),
        inlineDriver=digest(Path(__file__)),
        inline={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong mixed selection")
    return initial.profiles(initial.LANE)


def arguments(lane, label):
    require(lane == LANE, "Wrong mixed selection")
    return initial.arguments(initial.LANE, label)


def verify(src, meta, group):
    bound(initial.verify, projected=projected)(src, meta | {"dialogs": meta["inline"]}, group)


if __name__ == "__main__":
    raise SystemExit(base.cli((LANE,), globals()))
