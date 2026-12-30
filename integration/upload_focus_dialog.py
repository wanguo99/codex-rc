"""Temporary 015 same-thread B workspace, mixed selection and dialog controls."""

from hashlib import sha256
from pathlib import Path

from batch import require
from scripts.build.common import digest
import upload_focus as base

LANE = "dialog"
CASES = (
    "cancel",
    "escape",
    "enter",
    "backdrop",
    "drag",
    "stable",
    "conflict",
    "gateway",
    "malformed",
    "mismatch",
)
SEGMENT = "upload_focus_dialog.mjs"
ASSETS = "workspace/fixture-assets.mjs"
SERVER = "cb3d06a9d953d5bd1762ffb36cab5522022ef6414cc1dbb0340e56b96fcd98b1"
INPUT = "2e5d258d60c60e2fd8de2b7dd54f52b79c7bad0bd1f9528f0241460206bb6f0d"


def projected():
    path = base.HERE / SEGMENT
    require(path == path.resolve() and digest(path) == INPUT, "Changed observations")
    cut = base.original(base.CATALOG).decode().index("async function scenario(")
    prefix = base.original(base.CATALOG).decode()[:cut]
    part = path.read_text()
    require(part.count("const touch = false") == 1, "Unknown profile")
    return {
        f"fe13/offer-{view}.test.mjs": (
            prefix
            + part.replace(
                "const touch = false", "const touch = true" if view == "touch" else "const touch = false"
            )
        ).encode()
        for view in base.lab.VIEWS
    }


def fingerprints():
    return dict(
        **base.fingerprints(),
        dialogDriver=digest(Path(__file__)),
        dialogSegment=INPUT,
        server=SERVER,
        dialogs={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong dialog suite")
    return [f"B-{engine}-{view}" for view in base.lab.VIEWS for engine in base.lab.ENGINES]


def arguments(lane, label):
    require(label in profiles(lane), "Unexpected group or browser")
    _, engine, view = label.split("-")
    return engine, [
        "node",
        "--test",
        "--test-reporter=tap",
        "--test-concurrency=1",
        str(base.TESTS / f"fe13/offer-{view}.test.mjs"),
    ]


def verify(src, meta, group):
    require(group == "B", "Mock workspace uses B only")
    base.verify(src, meta, group)
    server = src / base.TESTS / ASSETS
    require(server.resolve() == server and digest(server) == SERVER, "Changed asset server")
    for name, body in projected().items():
        path = src / base.TESTS / name
        require(path.resolve() == path, "Linked observation")
        if not path.exists():
            with path.open("xb") as out:
                out.write(body)
        require(digest(path) == meta["dialogs"][name], "Wrong observation")


if __name__ == "__main__":
    raise SystemExit(base.cli((LANE,), globals()))
