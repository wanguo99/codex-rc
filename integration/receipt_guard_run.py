"""Run only the approved A/B receipt and in-memory configuration fixtures, serially."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from paired import ENGINES, prepare
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser

PINNED = {
    "001": "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156",
    "010": "40a0e693580caab9910849825763773f13ed8796a64a36ba8ce72dc17e76d535",
}
PREFIX = Path("scripts/frontend_acceptance")
FILES = (
    "receipt_publication_pair.mjs",
    "receipt_publication_pair.py",
    "receipt_targets_pair.mjs",
    "receipt_targets_pair.py",
    "terminal_binding_pair.mjs",
    "terminal_binding_pair.py",
    "terminal_probe.mjs",
    "terminal_probe.py",
    "single_target.py",
    "runtime_pair.py",
    "registry_fixture.mjs",
)
CASES = ("guard", "binding")
VIEWS = ("desktop", "touch")


def sources(number, group, matrix, diagnostic):
    require(group in ("A", "B") and number in PINNED, "Unsupported group")
    path = ROOT / "docs/acceptance" / number / "matrix.json"
    require(digest(path) == PINNED[number], "Different matrix")
    public = json.loads(path.read_bytes())
    pins = read_pins(ROOT / "integration/batches" / (number + ".json"))
    src = context(matrix, pins)
    target, build = checked_group(matrix, src, group)
    require(
        public["groups"][group] == build
        and public["branches"] == src[0]["branches"]
        and public["sources"] == src[1]
        and public["batch"] == src[0]["batch"]
        and {key: public[key] for key in src[2]} == src[2],
        "This build is not the selected group",
    )
    original = {k: git(ROOT, "show", pins[FE] + ":" + str(PREFIX / k)) for k in FILES}
    drivers = dict(original)
    tools = [Path(__file__)]
    if diagnostic:
        from receipt_guard_probe import instrument

        drivers.update(instrument(original))
        tools.append(Path(__file__).with_name("receipt_guard_probe.py"))
    binding = dict(
        number=number,
        group=group,
        matrix=digest(path),
        batch=public["batch"],
        run=build["run"],
        web=build["frontendSha256"],
        pins=pins,
        diagnostic=diagnostic,
        originals={k: sha256(v).hexdigest() for k, v in original.items()},
        copies={k: sha256(v).hexdigest() for k, v in drivers.items() if original[k] != v},
        tools={p.name: digest(p) for p in tools},
    )
    return src[0], target, build, binding, drivers


def command(case, view):
    require(case in CASES and view in VIEWS, "Unknown input")
    runner = [sys.executable, "-B", "-W", "error"]
    if case == "guard":
        runner += [str(PREFIX / "receipt_publication_pair.py"), "--case", "guard"]
    else:
        runner = [
            "/usr/bin/env",
            "FE9_BINDING=config",
            *runner,
            str(PREFIX / "terminal_binding_pair.py"),
            "--simulation",
        ]
    return runner + (["--narrow"] if view == "touch" else [])


def run(a):
    matrix = a.matrix.resolve(strict=True)
    folder = a.folder.absolute()
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        folder.resolve() == folder
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, sys.prefix)),
        "A new private directory away from source and input trees is required",
    )
    version, target, build, binding, drivers = sources(a.number, a.group, matrix, a.diagnostic)
    selected = list(product(a.cases, a.engines, a.views))
    require(selected and len(selected) == len(set(selected)), "Repeated or empty input")
    folder.mkdir(mode=0o700)
    with TemporaryDirectory(dir=folder) as tmp:
        src, _ = prepare(Path(tmp), target, version, a.group, matrix, browsers)
        for k, body in drivers.items():
            path = src / PREFIX / k
            require(digest(path) == binding["originals"][k], "Unexpected fixture source")
            if k in binding["copies"]:
                path.write_bytes(body)

        def check():
            require(
                manifest(src / "frontend/dist")["sha256"] == build["frontendSha256"]
                and all((src / PREFIX / k).read_bytes() == v for k, v in drivers.items()),
                "Test source or Web changed",
            )

        check()
        (folder / "inputs.json").write_text(json.dumps(dict(binding=binding, selected=selected)))
        with (folder / "attempts.jsonl").open("x") as index:
            failures = 0
            for case, engine, view in selected:
                tag = "-".join((case, engine, view))
                result = run_browser(src, browsers, folder, engine, tag, command(case, view))
                row = dict(
                    case=case,
                    engine=engine,
                    view=view,
                    exit=result.returncode,
                    log=digest(folder / (tag + ".log")),
                )
                print(json.dumps(row), file=index, flush=True)
                print(a.group, tag, result.returncode, flush=True)
                failures += bool(result.returncode)
        check()
    return int(bool(failures))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=PINNED)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--group", choices=("A", "B"), required=True)
    p.add_argument("--cases", choices=CASES, nargs="+", required=True)
    p.add_argument("--engines", nargs="+", choices=ENGINES, required=True)
    p.add_argument("--views", nargs="+", choices=VIEWS, required=True)
    p.add_argument("--diagnostic", action="store_true")
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use a non-root venv")
    return run(p.parse_args())


if __name__ == "__main__":
    sys.exit(main())
