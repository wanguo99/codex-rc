"""019 focused rechecks. Validate current routes independently before running the pinned Rust verifier."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from batch import BE, FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
import restart_018 as sandbox
from scripts.build.common import digest
import service_018 as service
import service_018_contrast as direct
import service_018_import as migration
import service_018_interactions as held
import service_018_ui as ui
from timing_review import change

PINS = ROOT / "integration/batches/019.json"
PIN_SHA = "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f"
CURRENT = "ce0805bf2f6ba89e6bcda0fbbe00dcecfe3f4de3e4dba2529ac0ca0f35241876"
PREVIOUS = "489a222061def46c6d9fa00805d22ae2fdd0c1b28e28b30dbc25169e82a183c2"
WORKSPACE = "3250fe224eaa94a73256a774422564e9175c8d286664744667daf82157a61538"
PROJECT = "ae009412670fc87e68b1be91b38eb5718e4ac714d84935f45d61d8fbd32f23d4"
FLEET = "1a1996b7703243e1ca61d479aa334b3031bdf9efccd1ad96840881408d15e485"
VERIFIER = "e1fe3d9d670d28b22e20533894fd5078cba6d41506710bc37c06283aba549712"
IDENTITY = ("first_identity", "fleet_diagnostics", "import_recovery")
SUITES = (*IDENTITY, "pending_revisions", "project_boundary", "models")
MODES = ("api", "ui", "identity", "import", "held", "project", "fleet-rust", "upgrade")


def route_comparison(old, new):
    left, right = ([json.loads(line) for line in rows.splitlines()] for rows in (old, new))
    require(len(left) == len(right) and len({r["id"] for r in left}) == len(left), "Changed inventory rows")
    different = [(a, b) for a, b in zip(left, right, strict=True) if a != b]
    require(len(different) == 1, "Review all 019 contract changes")
    a, b = different[0]
    require(
        a["id"] == "H079"
        and (a | {"behavior": b["behavior"]}) == b
        and b["behavior"].startswith(a["behavior"])
        and "import_verification_required" in b["behavior"]
        and "导入后需验证此连接" in b["behavior"],
        "Review different behavior, route or identity",
    )
    require(
        sha256(old).hexdigest() == PREVIOUS and sha256(new).hexdigest() == CURRENT, "Different H079 sources"
    )


def reviewed(suites):
    pins, ids = bound(
        service.reviewed,
        PINS=PINS,
        PIN_SHA=PIN_SHA,
        CHECKED=tuple(p for p in service.CHECKED if p != service.CONTRACT),
        SUITES=SUITES,
    )(suites)
    path = ":" + service.CONTRACT
    route_comparison(git(ROOT, "show", service.INVENTORY + path), git(ROOT, "show", pins["main"] + path))
    require(
        sha256(git(ROOT, "show", pins[BE] + ":scripts/test_rust_fleet_diagnostics.py")).hexdigest() == FLEET,
        "Review H029 fixture",
    )
    require(
        sha256(git(ROOT, "show", pins[FE] + ":rust-frontend/tests/workspace/fixture.mjs")).hexdigest()
        == WORKSPACE,
        "Review model UI fixture",
    )
    return pins, ids


def verifier(raw):
    require(sha256(raw).hexdigest() == VERIFIER, "Review Rust verifier")
    return change(
        raw.decode(),
        "locks[path] == expected == hashlib.sha256(raw).hexdigest(),",
        f"""locks[path] == expected
            and hashlib.sha256(raw).hexdigest() == ({CURRENT!r} if path == {service.CONTRACT!r} else expected),""",
    )


def stage(*args):
    lab = service.stage(*args)
    # Keep all candidate files intact. Bind the test-only verifier to the independently
    # inspected 019 H079 wording and retain the original route and inventory checks.
    target = lab / service.CONTRACT
    raw = git(ROOT, "show", service.INVENTORY + ":" + service.CONTRACT)
    route_comparison(raw, target.read_bytes())
    script = lab / "scripts/rust_matrix.py"
    script.write_text(verifier(script.read_bytes()))
    return lab


def project_probe(raw):
    require(sha256(raw).hexdigest() == PROJECT, "Review H101 fixture")
    anchor = """            ("short write" if short else "revocation", response.status_code, offsets),
        )"""
    return change(
        raw.decode(),
        anchor,
        anchor
        + """
        print("INT H101", int(rust), int(short), response.status_code,
              int(offsets==[0]), int(set(directory.iterdir())==before), flush=True)""",
    )


def project_observations(text):
    seen = []
    for row in re.findall(r"^INT H101 (\d) (\d) (\d{3}) (\d) (\d)$", text, re.M):
        side, short, code, offset, clean = map(int, row)
        require(offset == clean == 1, "Review writes and rollback")
        seen.append((side, short, code))
    require(
        [(side, short) for side, short, _ in seen] == [(0, 0), (1, 1), (1, 0)],
        "Review interrupted H101 order",
    )
    return dict(
        python=seen[0][2], rust=seen[-1][2], rustShort=seen[1][2], onlyOffsetZero=True, unchangedFiles=True
    )


def project(args):
    args.suite = ["project_boundary"]

    def add_probe(*opts):
        lab = stage(*opts)
        path = lab / "scripts/test_rust_project_boundary.py"
        path.write_text(project_probe(path.read_bytes()))
        return lab

    status = bound(service.run, reviewed=reviewed, execute=bound(service.execute, stage=add_probe))(args)
    root = args.output
    log = root / "captures/project_boundary.log"
    data = json.loads((root / "service.json").read_bytes())
    observed = project_observations(log.read_text()) if not status else {}
    if observed:
        for side in ("python", "rust"):
            sample = data["results"]["http"]["H101"][side]
            require(
                any(str(observed[side]) in codes for codes in sample.values()),
                "No corresponding H101 capture",
            )
    matched = bool(observed) and observed["python"] == observed["rust"]
    proof = {key: value for key, value in data.items() if key not in ("suites", "results")}
    proof.update(
        detail=digest(log),
        matched=matched,
        observations=observed,
        fixture=PROJECT,
        probe=digest(root / "lab/scripts/test_rust_project_boundary.py"),
    )
    with (root / "project.json").open("x") as f:
        print(json.dumps(proof, separators=(",", ":")), file=f)
    print(args.pair, observed, matched, flush=True)
    return int(not matched)


def import_browser():
    text = change(
        migration.BROWSER,
        " stage=2",
        """ stage=2
 const statusReads=[]
 page.on('request',r=>{if(r.method()==='GET'&&r.url()===link+'/status')statusReads.push(r)})""",
    )
    return change(
        text,
        " const [read]=await Promise.all([page.waitForResponse(r=>r.url()===link+'/status'",
        """ const prior=statusReads.length
 const [read]=await Promise.all([page.waitForResponse(r=>statusReads.indexOf(r.request())>=prior && r.url()===link+'/status'""",
    )


def python_upgrade(args):
    g = args.pair
    require(g in ("A", "B"), "Python group required")
    matrix = args.matrix.absolute()
    root = args.output.absolute()
    root.mkdir(mode=0o700)
    pins, _ = reviewed(IDENTITY)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, g)
    program = target / "backend/codex-rc"
    client = Path(__file__).with_name("target_019_service_upgrade.py")
    with TemporaryDirectory(dir=root) as scratch:
        src = bound(sandbox.stage, FIXTURES=("rollback_probe.py",))(
            Path(scratch), matrix, source[0], target, pins[BE], g, args.browsers
        )
        shutil.copyfile(client, src / "restart_018_probe.py")
        browser = src / "scripts/import-ui.mjs"
        browser.write_text(import_browser())
        code, out, err = sandbox.launch(
            src, root, program, args.browsers.resolve(strict=True), (g, "upgrade", "chromium", "desktop")
        )
        require(digest(program) == proof["binarySha256"], "Different Python program")
        raw = out.read_bytes().splitlines()
        phases = [line[6:].decode() for line in raw if line.startswith(b"PHASE ")]
        require(set(phases) <= {"upgraded", "offline", "verified"}, "Unknown upgrade step")
        observations = [json.loads(line[3:]) for line in raw if line.startswith(b"UI ")]
        summaries = [json.loads(line[10:]) for line in raw if line.startswith(b"MIGRATION ")]
        require(len(observations) <= 1 and len(summaries) <= 1, "Repeated upgrade evidence")
        observed = observations[0] if observations else {}
        expected = dict(step=6, code=1, expected=1, fallback=0, reconnect=1, blocked=0, errors=0)
        require(
            not observed
            or observed.keys() == expected.keys()
            and all(type(v) is int and 0 <= v < 100 for v in observed.values()),
            "Invalid UI trace",
        )
        summary = summaries[0] if summaries else {}
        if summary:
            require(
                summary
                == dict(
                    before=24,
                    after=25,
                    backup=24,
                    initialAuth=0,
                    manualAuth=1,
                    afterRestart=2,
                    epochs=2,
                    unchangedPassword=True,
                    oldSessionRevoked=True,
                    assets=sandbox.tls_files(src / "frontend/dist"),
                ),
                "Unexpected migration proof",
            )
        accepted = (
            not code
            and bool(summary)
            and phases == ["upgraded", "offline", "verified"]
            and observed == expected
        )
        row = dict(
            batch=source[0]["batch"],
            group=g,
            run=proof["run"],
            web=proof["frontendSha256"],
            binary=proof["binarySha256"],
            exit=code,
            accepted=accepted,
            observation=observed,
            summary=summary,
            phases=phases,
            log=digest(out),
            errors=digest(err),
            client=digest(client),
            browser=digest(browser),
            sandbox=digest(Path(sandbox.__file__)),
        )
    with (root / "upgrade.json").open("x") as f:
        print(json.dumps(row, separators=(",", ":")), file=f)
    print(g, code, phases, observed, accepted, flush=True)
    return int(not accepted)


def invoke(args):
    if args.mode == "upgrade":
        return python_upgrade(args)
    if args.mode == "api":
        return bound(direct.run, reviewed=reviewed)(args)
    if args.mode == "ui":
        return bound(ui.run, reviewed=reviewed, FIXTURES=ui.FIXTURES | {"B": WORKSPACE})(args)
    require(args.pair in ("C", "D"), "Rust pair required")
    if args.mode == "project":
        return project(args)
    if args.mode in ("held", "import"):
        adapter = SimpleNamespace(
            run=bound(service.run, reviewed=reviewed),
            stage=stage,
            execute=service.execute,
            command=service.command,
            REGISTER=service.REGISTER,
        )
        if args.mode == "import":
            return bound(migration.run, service=adapter, BROWSER=import_browser())(args)
        return bound(held.run, service=adapter)(args)
    require(args.mode in ("identity", "fleet-rust"), "Unknown recheck")
    args.suite = list(IDENTITY)
    command = service.command
    if args.mode == "fleet-rust":
        args.suite = ["fleet_diagnostics"]
        register = change(
            service.REGISTER,
            "driver.main()",
            """driver.OPTIONS["fleet_diagnostics"]=["--candidate-only"]
driver.main()""",
        )
        command = bound(command, REGISTER=register)
    launch = bound(
        service.run, reviewed=reviewed, execute=bound(service.execute, stage=stage, command=command)
    )
    return launch(args)


def run(args):
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Private Linux venv required",
    )
    os.umask(0o077)
    pins, _ = reviewed(IDENTITY)
    root = args.output.absolute()
    require(
        root == root.resolve()
        and root.is_relative_to(ROOT / ".local")
        and not root.exists()
        and not root.is_relative_to(args.matrix.absolute()),
        "Use fresh private output",
    )
    batch = context(args.matrix.absolute(), pins)[0]["batch"]
    proof = dict(
        batch=batch,
        pins=pins,
        mode=args.mode,
        groups=(args.groups if args.mode == "api" else list("AB") if args.mode == "ui" else [args.pair]),
        contract=CURRENT,
        originalVerifier=PREVIOUS,
        originalInventory=service.INVENTORY,
        tools={
            f.name: digest(f)
            for f in [Path(__file__), *(Path(m.__file__) for m in (service, direct, ui, migration, held))]
        },
    )
    result = invoke(args)
    if args.mode not in ("api", "ui", "upgrade"):
        require(digest(root / "lab" / service.CONTRACT) == CURRENT, "Different final H079 source")
        proof.update(verifier=digest(root / "lab/scripts/rust_matrix.py"), sourceVerifier=VERIFIER)
    proof.update(exit=result)
    files = (
        "contrast.jsonl",
        "ui.jsonl",
        "service.json",
        "import-ui.json",
        "held.json",
        "project.json",
        "upgrade.json",
    )
    proof.update(evidence={name: digest(root / name) for name in files if (root / name).is_file()})
    with (root / "019.json").open("x") as f:
        print(json.dumps(proof, separators=(",", ":")), file=f)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--mode", choices=MODES, required=True)
    cli.add_argument("--groups", choices=list("ABCD"), nargs="+", default=list("ABCD"))
    cli.add_argument("--pair", choices=list("ABCD"))
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(cli.parse_args()))
