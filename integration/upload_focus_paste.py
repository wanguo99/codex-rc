"""Control for an already focused, still available text editor. No system clipboard."""

from hashlib import sha256
from pathlib import Path

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import upload_focus as base
import upload_focus_dialog as initial
import upload_focus_inline as inline

LANE = "paste"
CASES = ("cancel", "escape", "backdrop")


def projected():
    replace = base.lab.extra.replace
    name = "fe13/offer-desktop.test.mjs"
    source = inline.projected()[name].decode()
    source = replace(
        source,
        """  const trigger = button(page, '添加附件')
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), trigger.press('Enter')])""",
        "  const trigger = editor",
    )
    source = replace(
        source,
        "  await picker.setFiles(items)",
        """  await editor.evaluate((input, choices) => {
    const data = new DataTransfer()
    for (const [name, type, bytes] of choices)
      data.items.add(new File([new Uint8Array(bytes)], name, { type }))
    const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', { value: data })
    input.dispatchEvent(event)
  }, items.map((v) => [v.name, v.mimeType, [...v.buffer]]))""",
    )
    return {name: source.encode()}


def fingerprints():
    return dict(
        **inline.fingerprints(),
        pasteDriver=digest(Path(__file__)),
        paste={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong input")
    return [name for name in initial.profiles(initial.LANE) if name.endswith("-desktop")]


def arguments(lane, label):
    require(label in profiles(lane), "Wrong input")
    engine, command = initial.arguments(initial.LANE, label)
    return engine, [
        *command[:-1],
        "--test-name-pattern=^INT[.]focus (?:" + "|".join(CASES) + ")$",
        command[-1],
    ]


def verify(src, meta, group):
    bound(initial.verify, projected=projected)(src, meta | {"dialogs": meta["paste"]}, group)


if __name__ == "__main__":
    raise SystemExit(base.cli((LANE,), globals()))
