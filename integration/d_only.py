"""001 only. Inspect five failed Rust/Web archive inputs and one C upload control in isolation."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
import upload_destination as lab
from web_lab import run_browser

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/001"
PINS = "83932ae1eba2ccae4bb382780d5ff55cf98e5023941ce8b15d28ecef50579b65"
MATRIX = "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156"
SCRIPTS = Path("scripts/frontend_acceptance")
VERSION = "05ab68e4d84c279560b83102500e9aedc8f54a3a"
TOOLS = {
    "upload_destination.py": "f1f6ccd4b174b0eea8328bda0d54931599b461e97c98bb5d1704a8805a820203",
    "completion_groups.py": "be36e8ab8147dab781e39e10034ab99049c4e082485369fb112466afac800a59",
    "web_lab.py": "91d6c06280442dbf0e9a5dee1adaa2f03663eb402dacc13f26547cb2214646f9",
    "paired.py": "967eb7b86073328301f3bdb4101f3b7864374176bb88db7a77ac92252b094b21",
}
FIXTURES = {
    "registry_fixture.mjs": "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
    "upload_receipt_pair.mjs": "c3f51e3e89dee514440b61d1f6d89e7160641979b45b0290ee29ce8049c66a61",
    "interaction_obsolete_pair.mjs": "318158e1a3e04a2ec8aefa6b40ab773f3b5abe844b9babdcc6301dff1b7d47d1",
    "receipt_resume_pair.mjs": "c2527dcd5f59c38c6c651e87d22e8d8a085fee8b1036c671481d9a73a3eff1a2",
    "upload_receipt_pair.py": "038f7e7c8a1e50c6be63c35158f63b05366b9f8481080e2573180444f9dbbfc7",
    "interaction_obsolete_pair.py": "f11c7df148056e04457ede1984f933d1547c089abbd1226d57a34a06f7d2fbfb",
    "receipt_resume_pair.py": "0d3d47d3e5a07514d74acb6e0894f9bea51c519b5b18b8b57f5e7ad54b818c5b",
    "task_fixture_pair.py": "1d631263ff96d4c329186edd3a0719ee198ab48caa35c634b96c3007444a382b",
    "receipt_targets_pair.py": "4e8308668b21344eeb910766288bc8e5aac59038532cfcc3ec46ffadad1cc2aa",
    "interaction_targets_pair.py": "794eebe052dc23982c98f25d1dfe4e8e239a55691f8964091d67c1dcf077e9c1",
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
    "runtime_pair_targets.py": "bf5bdd8874e75ddc9a7bd53fbdcf721e6615cebb873802c084697ff33a36a8dc",
    "single_target.py": "a7d729c5667c775b34cb26fbdde7370e6e38133052b3e1d1437d0883ee5f1cca",
}
CASES = {
    "D-upload": ("firefox", "upload_receipt_pair", "expired", False),
    **{f"D-{n}": ("firefox", "interaction_obsolete_pair", f"expired{n}", True) for n in (401, 403, 404)},
    "D-logout": ("chromium", "receipt_resume_pair", "logout", False),
    "C-upload": ("firefox", "upload_receipt_pair", "expired", False),
}


def original(name):
    raw = git(ROOT, "show", f"{VERSION}:{SCRIPTS}/{name}")
    require(sha256(raw).hexdigest() == FIXTURES[name], "Unexpected scenario")
    return raw


def project(name):
    """Only modify private test copies. Observe values without evaluating any extra branch."""
    lines = original(name).decode().splitlines(keepends=True)

    def replace(n, marker, statement):
        line = lines[n - 1]
        require(line.count(marker) == 1 and "\n" not in statement, "Changed marker")
        lines[n - 1] = line.replace(marker, statement)

    def append(n, statement):
        require(lines[n - 1].endswith("\n") and "\n" not in statement, "Invalid insertion")
        lines[n - 1] = lines[n - 1][:-1] + "; " + statement + "\n"

    if name == "registry_fixture.mjs":
        append(111, "if (globalThis.onStopped) await globalThis.onStopped().catch(() => {})")
        replace(
            122,
            "console.log(JSON.stringify(report))",
            "console.log(JSON.stringify({...report, observed:globalThis.trace}))",
        )
    elif name == "upload_receipt_pair.mjs":
        append(
            195,
            """const m=globalThis.trace={control:0,control401:0,files:0,files401:0,sessions:0}; page.on('response',r=>{if (r.url()===urls[0]) {m.control++;m.control401+=Number(r.status()===401)} if (r.url()===url){m.files++;m.files401+=Number(r.status()===401)} if(r.url()===api+'auth/session')m.sessions++})""",
        )
        append(
            197,
            """m.login=true; globalThis.onStopped=async()=>{const x=await page.evaluate(()=>[window.uploadProbe.expired,window.uploadProbe.files.length,document.querySelectorAll('.workspace').length]); [m.eventsAfter,m.filesAfter,m.workspacesAfter]=x}""",
        )
        for n, key, expression in (
            (200, "admitted", "!name"),
            (201, "http401", "(await known('code')) === 401"),
            (202, "anonymous", "!(await (await verify).json()).authenticated"),
            (203, "single", "changes.filter((u) => u === url).length === 1"),
            (204, "event", "(await page.evaluate(() => window.uploadProbe.expired === 1))"),
            (205, "closed", "!(await page.locator('.workspace').count())"),
        ):
            replace(n, expression, f"(m.{key} = {expression})")
    elif name == "interaction_obsolete_pair.mjs":
        append(117, "globalThis.trace={login:true}")
        append(174, "const m=globalThis.trace; m.offline=true")
        append(180, "m.aborted=true")
        append(
            194,
            """Object.assign(m,{waiting:true,queries:0,replies:0,ok:0}); page.on('request',r=>{if(r.url().startsWith(a.base+'/threads?'))m.queries++}); page.on('response',r=>{if(r.url().startsWith(a.base+'/threads?')){m.replies++;m.ok+=Number(r.ok())}})""",
        )
        append(195, "m.scanned=true")
        append(197, "m.renewed=true")
        append(200, "m.late=true")
        append(204, "m.verified=true")
    elif name == "receipt_resume_pair.mjs":
        append(191, "const m=globalThis.trace={login:true}")
        append(
            207,
            "m.inspect=true; globalThis.onStopped=async()=>{m.resumeAfter=await resume.count();m.inspectAfter=await inspect.count()}",
        )
        replace(214, "(await resume.count())", "(m.resumeCount=await resume.count())")
        replace(214, "(await resume.isDisabled())", "(m.disabled=await resume.isDisabled())")
        append(215, "m.held=true")
        append(278, "m.list=true")
        append(288, "m.loggedOut=true")
    return "".join(lines).encode()


def inputs(matrix):
    pins = HERE / "batches/001.json"
    require(
        digest(pins) == PINS
        and digest(PUBLIC / "matrix.json") == MATRIX
        and all(digest(HERE / f) == v for f, v in TOOLS.items()),
        "Review driver or pins",
    )
    pins = read_pins(pins)
    pub = read(PUBLIC / "matrix.json")
    src = context(matrix, pins)
    require(
        pins[FE] == VERSION
        and src[0]["branches"] == pub["branches"]
        and src[1] == pub["sources"]
        and src[2] == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Wrong assembly",
    )
    targets = {}
    groups = {}
    for group in "CD":
        target, proof = checked_group(matrix, src, group)
        require(proof == pub["groups"][group], "Wrong binary")
        targets[group] = target
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            binary=proof["binarySha256"],
            served=tls_files(target / "frontend/dist"),
        )
    return targets, dict(
        batch=pub["batch"],
        matrix=MATRIX,
        groups=groups,
        driver=digest(Path(__file__)),
        scripts={k: sha256(project(k)).hexdigest() for k in FIXTURES},
    )


def args(key):
    engine, entry, case, narrow = CASES[key]
    return engine, [
        sys.executable,
        "-B",
        str(SCRIPTS / (entry + ".py")),
        "--case",
        case,
        *(["--narrow"] if narrow else []),
        "--rust-binary",
        "candidate",
    ]


def run(matrix, folder, labels):
    os.umask(0o077)
    browsers = Path.home() / ".cache/ms-playwright"
    require(
        os.geteuid()
        and sys.prefix != sys.base_prefix
        and __debug__
        and all(p == p.resolve() for p in (matrix, browsers, folder))
        and not any(folder.is_relative_to(q) for q in (matrix, ROOT, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use isolated, new private output",
    )
    require(labels == [k for k in CASES if k in labels] and labels, "Unknown or repeated run")
    targets, source = inputs(matrix)
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as f:
        print(json.dumps(dict(**source, labels=labels), sort_keys=True), file=f)
    with (folder / "results.jsonl").open("x") as ledger:
        for group in "DC":
            selection = [k for k in labels if k[0] == group]
            if not selection:
                continue
            with TemporaryDirectory(dir=folder) as tmp:
                src = lab.stage(Path(tmp), targets[group], matrix, browsers, group)
                for name, expected in FIXTURES.items():
                    path = src / SCRIPTS / name
                    require(path.resolve() == path and digest(path) == expected, "Changed source")
                    if name.endswith(".mjs"):
                        path.write_bytes(project(name))
                for key in selection:
                    proof = source["groups"][group]
                    require(
                        digest(src / "candidate") == proof["binary"]
                        and manifest(src / "frontend/dist")["sha256"] == proof["web"]
                        and all(digest(src / SCRIPTS / k) == v for k, v in source["scripts"].items()),
                        "Changed experiment",
                    )
                    engine, cmd = args(key)
                    start = datetime.now(timezone.utc).isoformat()
                    code = run_browser(src, browsers, folder, engine, key, cmd).returncode
                    finish = datetime.now(timezone.utc).isoformat()
                    row = dict(
                        key=key, start=start, finish=finish, exit=code, log=digest(folder / (key + ".log"))
                    )
                    print(json.dumps(row, sort_keys=True), file=ledger, flush=True)
                    print(key, code, flush=True)
    require(source == inputs(matrix)[1], "Source changed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--cases", nargs="+", choices=tuple(CASES), default=list(CASES))
    a = p.parse_args()
    run(a.matrix.absolute(), a.folder.absolute(), a.cases)
