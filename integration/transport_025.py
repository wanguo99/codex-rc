"""INT-086. Preserve the 022 upload and storage observations on 025 C/D Rust binaries."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from uuid import uuid4

from ab024_seen import stage
from ab024_transport import ENGINES
from batch import BE, FE, INT, ROOT, git, require
from candidate_controls import bound
from h108_025 import inputs, PUBLIC
from message_states import unique
import restart_018
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from timing_review import change
from transport_022_results import verdict

PROJECT = "scripts/test_rust_project_boundary.py"
PROJECT_HASH = "cd6323dd362409fad89d483162e9fb5302a1e1e4a51e62f0bcb3a665ddd82187"
PAGE = "transport_022_page.mjs"
PROBE = "transport_022_probe.py"
ORIGINAL = (PAGE, PROBE, "transport_022_results.py", "restart_018.py", "ab024_transport.py")

RUST = """
if __name__ == "__main__":
    assert __debug__ and sys.argv[1:] == ["GROUP", "transport", "desktop"]
    binary = Path("/rc/GROUP")
    assert Path.cwd() == Path("/lab") and Path.home() == Path("/r/home") and binary.is_file()
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    os.umask(0o077)
    rotate = project.rotate
    start = project.start_rust
    edge = project.free_port()

    def local_start(root, port, executable):
        assert executable == binary and project.CAP == 131072
        assert port > 1024 and port not in (6202, 7002, 8001)
        assert edge > 1024 and edge not in (6202, 7002, 8001, port)
        config = root / "test.toml"
        origins = [f"https://127.0.0.1:{p}" for p in (port, edge)]
        with config.open("a") as stream:
            print("origins = " + json.dumps(origins), file=stream)
        return start(root, port, executable)

    async def rotated(actor, previous, secret):
        result = await rotate(actor, previous, secret)
        PASSWORD.append(secret)
        return result

    with (
        TemporaryDirectory(dir="/r") as tmp,
        private_environment(Path(tmp)),
        patch.object(project, "rotate", rotated),
        patch.object(project, "CAP", 131072),
        patch.object(project, "exercise", exercise),
        patch.object(project, "start_rust", local_start),
    ):
        home = Path(tmp)
        asyncio.run(project.run(home, binary, None))
        checked = subprocess.run([binary, "-c", home / "test.toml", "--check"],
            capture_output=True, check=True, timeout=30, text=True)
        der = ssl.PEM_cert_to_DER_cert((home / "state/tls.crt").read_text())
        assert not checked.stderr and checked.stdout.splitlines() == [
            "HTTPS certificate SHA-256: " + sha256(der).hexdigest(),
            "Codex RC configuration, TLS and private schema 25 are valid.",
        ]
        print("INT packaged Rust", binary.name, "schema 25 TLS checked", flush=True)
    finish()
"""


def probe(source, group):
    require(group in ("C", "D"), "Expected a Rust group")
    prefix, _ = source.split('if __name__ == "__main__":')
    prefix = change(
        prefix,
        'sys.path.extend(["/lab/fe/scripts", "/lab/fe/scripts/frontend_acceptance"])\n'
        "import decision_086_adapter as adapter\nfrom decision_086_adapter import packaged, project",
        "import ssl\nimport subprocess\nimport test_rust_project_boundary as project",
    )
    prefix = change(prefix, "check(not rust and len(PASSWORD)", "check(rust and len(PASSWORD)")
    return prefix + RUST.replace("GROUP", group)


def page(source, engine):
    require(engine in ENGINES, "Unknown browser")
    if engine == "chromium":
        return source
    source = change(source, "const { chromium }", "const { " + engine + " }")
    return change(
        source,
        """await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})""",
        f"await {engine}.launch()",
    )


def scripts(pins, group, engine):
    files = {}
    for name in ORIGINAL:
        data = git(ROOT, "show", pins[INT] + ":integration/" + name)
        require(
            digest(Path(__file__).with_name(name)) == sha256(data).hexdigest(), "Changed original fixture"
        )
        files[name] = data.decode()
    return {PAGE: page(files[PAGE], engine), "restart_018_probe.py": probe(files[PROBE], group)}


def check(root, proof, contents):
    require(manifest(root / "frontend/dist")["sha256"] == proof["frontendSha256"], "Wrong Web")
    require(digest(root / PROJECT) == PROJECT_HASH, "Unexpected project fixture")
    require(all((root / k).read_text() == v for k, v in contents.items()), "Changed fixture")


def observe(group, engine, code, out, err):
    lines = out.read_text().splitlines()
    require(
        code == 0
        and err.stat().st_size == 0
        and len(lines) == 4
        and lines[0] == "CLIENT 0 0"
        and lines[1].startswith("OBS ")
        and lines[2] == f"INT packaged Rust {group} schema 25 TLS checked"
        and lines[3] == "PASS: 6 v2 HTTP operations validated against the reference route models",
        "Wrong service checks or browser diagnostics",
    )
    data = json.loads(lines[1][4:], object_pairs_hook=unique)
    require(data["page"]["browser"] == ENGINES[engine], "Wrong browser")
    evaluate = verdict
    if engine != "chromium":

        def version(pattern, value):
            require(pattern == r"[0-9]+(?:\.[0-9]+){3}", "Unexpected version check")
            return value == ENGINES[engine]

        evaluate = bound(verdict, re=SimpleNamespace(fullmatch=version))
    return dict(result=evaluate(data), observed=data)


def run(args):
    os.umask(0o077)
    root = args.output.absolute()
    matrix = args.matrix.resolve(strict=True)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and root == root.resolve()
        and root.is_relative_to(ROOT / ".local")
        and not root.is_relative_to(matrix)
        and root.parent.stat().st_uid == os.geteuid()
        and not root.parent.stat().st_mode & 0o077
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == root.parent,
        "Use private scratch and venv",
    )
    group = args.group
    pins, target, proof = inputs(matrix, group)
    program = target / "backend/codex-rc"
    if not args.read:
        require(args.modules, "Need offline dependencies")
        root.mkdir()
        (root / "attempt").write_text(uuid4().hex)
    attempt = (root / "attempt").read_text()
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Missing attempt")
    profile = {
        "attempt": attempt,
        "group": group,
        "proof": proof,
        "pins": pins,
        "matrix": digest(PUBLIC),
        "driver": digest(Path(__file__)),
        "project": PROJECT_HASH,
        "cases": {},
    }
    for engine in ENGINES:
        folder = root / engine
        src = folder / "src"
        contents = scripts(pins, group, engine)
        key = (group, "transport", engine, "desktop")
        path = folder / "-".join(key)
        status = folder / "exit"
        if not args.read:
            folder.mkdir()
            tree = pins["main"] + ":frontend" if group == "C" else pins[FE] + ":rust-frontend"
            stage(src, target, args.modules, tree, pins["main"], pins[BE])
            for filename, text in contents.items():
                with (src / filename).open("x") as f:
                    f.write(text)
            check(src, proof, contents)
            require(digest(program) == proof["binarySha256"], "Wrong program")
            code, _, _ = restart_018.launch(src, folder, program, Path.home() / ".cache/ms-playwright", key)
            status.write_text(str(code))
        check(src, proof, contents)
        require(digest(program) == proof["binarySha256"], "Wrong program")
        out, err = path.with_suffix(".out"), path.with_suffix(".err")
        row = dict(
            exit=int(status.read_text()),
            stdout=digest(out),
            stderr=digest(err),
            files={name: digest(src / name) for name in contents},
        )
        try:
            row.update(observe(group, engine, row["exit"], out, err))
        except ValueError:
            row.update(result="failed")
        profile["cases"][engine] = row
        print(group, engine, row["exit"], row["result"], flush=True)
    require(inputs(matrix, group) == (pins, target, proof), "Changed matrix")
    receipt = root / "run.json"
    if args.read:
        require(json.loads(receipt.read_bytes(), object_pairs_hook=unique) == profile, "Receipt mismatch")
    else:
        with receipt.open("x") as f:
            json.dump(profile, f, indent=2, sort_keys=True)
    print(attempt, digest(receipt))
    states = {row["result"] for row in profile["cases"].values()}
    return 2 if "failed" in states else int("repeat" in states)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=("C", "D"))
    cli.add_argument("--modules", type=Path)
    cli.add_argument("--read", action="store_true")
    raise SystemExit(run(cli.parse_args()))
