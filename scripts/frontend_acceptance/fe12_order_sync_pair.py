"""Run the positive two-device plan and gesture assertions against an isolated service.

Use the frozen test source as a template. Only the capability switch and
relative import locations change in a temporary file. The original Rust
negative expectations remain in their original runner.
"""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from plan_order_pair import PlanTarget
from single_target import run_single

HERE = Path(__file__).resolve().parent
DIGEST = "a0c1da307a4695c581c1eb984bd816c816c0e4947dd241a9dec5d44b332b1564"


def stage(folder):
    source = (HERE / "plan_order_pair.mjs").read_bytes()
    if sha256(source).hexdigest() != DIGEST:
        raise ValueError("Recheck the plan order fixture before reuse")
    current = source.decode().replace(
        "python = mode === 'python'", "supportsLayout = ['python', 'rust'].includes(mode)"
    )
    for old in ("if (python)", "if (!python)", "(python &&"):
        current = current.replace(old, old.replace("python", "supportsLayout"))
    files = ("./registry_fixture.mjs", "./reader_fixture.mjs", "../../frontend/tests/")
    for spec in files:
        uri = (HERE / spec).resolve().as_uri() + ("/" if spec.endswith("/") else "")
        current = current.replace("from '" + spec, "from '" + uri)
    path = folder / "plan_order_pair.mjs"
    path.write_text(current)
    return path


if __name__ == "__main__":
    with TemporaryDirectory(prefix="fe12-sync-") as work:
        run_single(PlanTarget, stage(Path(work)), __doc__)
