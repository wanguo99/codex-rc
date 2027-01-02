"""015, same account and thread. Keep late GET delivery separate from H101 in flight."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from batch import require
from scripts.build.common import digest
import upload_focus as base

LANE = "delay"
CASES = ("holdSame", "hold", "transitSame", "transit")
PAIR = "upload_focus_delay_pair.mjs"
DRIVER = "upload_focus_delay_probe.py"
SEGMENT = "upload_focus_delay.mjs"
INPUT = "ba30c0f41d9404d5ab20113c9fc0cf282d84abbb91357cd7d9bc4447b3a5dcce"


def projected():
    """Replace only the direct picker's action path. Never touch the original source."""
    lab = base.lab
    replace = lab.extra.replace
    part = base.HERE / SEGMENT
    require(part.resolve() == part and digest(part) == INPUT, "Changed delayed observation")
    a, b = lab.base.FIXTURES
    require(all(digest(base.HERE / n) == lab.TOOLS[n] for n in (a, b)), "Changed ordinary picker")
    py = (base.HERE / a).read_text()
    py = replace(py, 'CASES = ("stable", "visible", "late")', f"CASES = {CASES!r}")
    py = replace(
        py,
        'expected = FILES if case == "stable" else {"first.bin": FILES["first.bin"]}',
        'expected = {"large.txt": b"A" * 1048577}',
    )
    py = replace(py, 'if case == "stable"', 'if case.endswith("Same")')
    py = replace(py, b, PAIR)
    compile(py, DRIVER, "exec")
    js = (base.HERE / b).read_text()
    js = replace(js, "const stable = scenario === 'stable'", "const stable = scenario.endsWith('Same')")
    js = replace(js, "const late = scenario === 'late'", "const late = true")
    js = replace(
        js, "['stable', 'visible', 'late'].includes(scenario)", json.dumps(CASES) + ".includes(scenario)"
    )
    js = (
        js[: js.index("const files = ")]
        + """const files = [{ name: 'large.txt', mimeType: 'application/octet-stream', buffer: Buffer.alloc(1048577, 65) }]
"""
        + js[js.index("const counts = ") :]
    )
    js = (
        js[: js.index("  await activate(more)\n")]
        + part.read_text()
        + js[js.index("    const note = page.getByRole('status')") :]
    )
    js = replace(
        js, "      end.sameScope &&", "      counts.forwarded === Number(transit) && end.sameScope &&"
    )
    return {DRIVER: py.encode(), PAIR: js.encode()}


def fingerprints():
    return dict(
        **base.fingerprints(),
        delayDriver=digest(Path(__file__)),
        delaySegment=INPUT,
        delays={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong suite")
    return [f"{g}-chromium-desktop-{case}" for g in "BD" for case in CASES]


def arguments(lane, label):
    require(label in profiles(lane), "Wrong group, browser or delay")
    group, engine, _, case = label.split("-")
    return engine, [sys.executable, "-B", "-W", "error", str(base.lab.SCRIPTS / DRIVER), group, case]


def verify(src, meta, group):
    base.verify(src, meta, group)
    for name, body in projected().items():
        path = src / base.lab.SCRIPTS / name
        require(path.resolve() == path, "Linked test")
        if not path.exists():
            with path.open("xb") as out:
                out.write(body)
        require(digest(path) == meta["delays"][name], "Wrong projection")


if __name__ == "__main__":
    raise SystemExit(base.cli((LANE,), globals()))
