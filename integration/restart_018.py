"""018. Check SSH target management and work plan recovery on isolated single-file builds."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, ROOT, require
from evidence import checked_group, context
import paired
from prepare_matrix import extract
from replay import Journal
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_018 import reviewed
from timing_review import change

CASES = ("details", "forms", "enroll", "settings", "concurrent", "restart")
VIEWS = {"forms": ["both"], "settings": ["desktop"], "concurrent": ["both"]}
FIXTURES = ("restart_018_probe.py", "restart_018_pair.mjs", "rollback_probe.py")
FORM_COUNTS = {"phone", "item", "clicked", "pointer", "present", "disabled", "inert", "inside", "hit"}
RETURN_COUNTS = {"step", "rows", "listed", "back", "header", "resume", "dialogs"}


def observe_forms(folder):
    """Only on a failed original close, expose counters for its attempted input."""
    source = folder / "scripts/frontend_acceptance/ssh_forms_pair.mjs"
    require(
        digest(source) == "0b03e97be18270bafad4eb6a1cd352cd7af13ed80c513ba41b120eb297dc8866",
        "Review SSH fixture",
    )
    text = change(
        source.read_text(),
        "import { button, field, fixture, pair, check }",
        "import { button, field, fixture, pair, check, recordFailureCounts }",
    )
    text = change(
        text,
        "        await close()",
        """        await page.evaluate(()=>{
          window.closeEvents={pointer:0,clicked:0}
          for(const [event,key] of [['pointerdown','pointer'],['click','clicked']]){
            document.addEventListener(event,e=>{
              if(e.target.closest('button[aria-label="关闭连接详情"]'))++window.closeEvents[key]
            },{capture:true,once:true})
          }
        })
        try {
          await close()
        } catch(error) {
          const info=await page.evaluate(()=>{
            const el=document.querySelector('button[aria-label="关闭连接详情"]')
            const rect=el?.getBoundingClientRect()
            const x=rect?.x+rect?.width/2, y=rect?.y+rect?.height/2
            return {...window.closeEvents, present:Number(!!el),disabled:Number(!!el?.disabled),
              inert:Number(!!el?.closest('[inert]')),inside:Number(x>0 && x<innerWidth && y>0 && y<innerHeight),
              hit:Number(!!el?.contains(document.elementFromPoint(x,y)))}
          })
          recordFailureCounts({phone:Number(keyboard),item:index,...info})
          throw error
        }""",
    )
    source.write_text(text)
    return digest(source)


def selection(groups, cases, views):
    for values in (groups, cases, views):
        require(values and len(set(values)) == len(values), "Repeated or missing inputs")
    require(set(groups) <= set("AB") or list(cases) == ["restart"], "Management checks on A/B only")
    require("settings" not in cases or "desktop" in views, "Settings requires the desktop fixture")
    return [
        (group, case, "chromium", view)
        for group in groups
        for case in cases
        for view in VIEWS.get(case, views)
    ]


def stage(folder, matrix, source, target, pin, group, browsers):
    src, _ = paired.prepare(folder, target, source, group, matrix, browsers)
    extract(ROOT, pin, src / "rust", ("scripts",))
    for name in FIXTURES:
        base = src / "scripts/frontend_acceptance" if name.endswith(".mjs") else src
        require(not (base / name).exists(), "Probe name collision")
        shutil.copyfile(Path(__file__).with_name(name), base / name)
    return src


def launch(source, root, program, browsers, key):
    group, case, engine, view = key
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix, browsers):
        command.extend(["--ro-bind", path, path])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/rust/scripts:/lab/scripts:/lab/scripts/frontend_acceptance",
        PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        PLAYWRIGHT_BROWSER=engine,
        PYTHONDONTWRITEBYTECODE="1",
    )
    label = root / ("-".join(key))
    with (
        TemporaryDirectory(dir=root) as home,
        label.with_suffix(".out").open("xb") as out,
        label.with_suffix(".err").open("xb") as err,
    ):
        (Path(home) / "home").mkdir(mode=0o700)
        command += [
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--ro-bind",
            source,
            "/lab",
            "--ro-bind",
            program,
            "/rc/" + group,
            "--bind",
            home,
            "/r",
            "--chdir",
            "/lab",
            "--",
            sys.executable,
            "-B",
            "restart_018_probe.py",
            group,
            case,
            view,
        ]
        try:
            code = subprocess.run(
                command, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=210
            ).returncode
        except subprocess.TimeoutExpired:
            code = 124
    return code, label.with_suffix(".out"), label.with_suffix(".err")


def assess(case, view, checks, native):
    if native.get("verified") != 1:
        return False
    if case == "enroll":
        return native["auth"] == native["targets"] == 1 and {
            "W05-051." + suffix
            for suffix in (
                "dispatch",
                "receipt",
                "order",
                "single",
                "storage",
                "boundaries",
                "directory",
                "binding",
                "online",
                "ssh",
            )
        } <= set(checks)
    if "FE3.account.scope" not in checks:
        return False
    if case == "concurrent":
        return (
            {"W06-050", "W06-026", "W06-035.refusal", "W06-035"} <= set(checks)
            and checks.count("FE3.account.scope") == 2
            and native["targets"] == 1
        )
    if case == "settings":
        return {"W06-122", "W06-123", "W06-119", "W06-027", "W06-126"} <= set(checks) and native[
            "targets"
        ] == 0
    if case == "details":
        ids = ["W06-084", "W06-085", "W06-086", "W06-140" if view == "touch" else "W06-025"]
        return set(ids) <= set(checks) and checks.count("W06-083") == 2 and native["auth"] == 2
    if case == "forms":
        return (
            {f"W06-{j:03d}" for j in (99, 100, 101, 103, 104, 105)} <= set(checks)
            and checks.count("FE3.account.scope") == 2
            and checks.count("W06-044") == checks.count("W06-087") == 6
            and native["targets"] == 3
        )
    require(case == "restart", "Unknown input")
    return (
        {
            "INT.restart.before",
            "INT.restart.socket",
            "INT.restart.identity",
            "W19-115.restart",
            "INT.restart.checked",
        }
        <= set(checks)
        and native["auth"] == native["epochs"] == 2
        and native["restart"] == 1
        and native["resumeAfter"] == native["start"] == native["reply"] == 0
    )


def collect(code, out, err, proof, assets, key):
    group, case, engine, view = key
    logs = out.read_bytes().splitlines()
    native = [json.loads(s[7:]) for s in logs if s.startswith(b"NATIVE ")]
    reports = [json.loads(s) for s in logs if s.startswith(b'{"engine":')]
    require(len(native) <= 1 and len(reports) <= 1, "Multiple reports per input")
    metrics = native[0] if native else {}
    require(
        metrics.keys()
        <= {"auth", "targets", "verified", "epochs", "restart", "resumeAfter", "start", "reply", "resumes"}
        and all(type(v) is int and 0 <= v < 1000 for v in metrics.values()),
        "Only bounded counters may be published",
    )
    data = reports[0] if reports else {}
    row = paired.summarize(data, code, engine, group, case, proof["frontendFiles"], view)
    ids = row["checks"]
    bound = row["assets"] and all(data.get(k) == v for k, v in assets.items())
    ok = bound and row["passed"] and assess(case, view, ids, metrics)
    state = "passed" if ok else "timeout" if code == 124 else "failed" if data else "no-report"
    details = dict(
        native=metrics,
        exit=code,
        checks=ids,
        assets=bound,
        output=digest(out),
        errors=digest(err),
    )
    for name in ("browser", "failure"):
        if name in row:
            details[name] = row[name]
    if data.get("kind") in ("assertion", "timeout", "exception"):
        details["kind"] = data["kind"]
    if type(data.get("line")) is int:
        details["line"] = data["line"]
    if "failureCounts" in data:
        observed = data["failureCounts"]
        require(
            case in ("forms", "restart")
            and observed.keys() == (FORM_COUNTS if case == "forms" else RETURN_COUNTS)
            and all(type(n) is int and 0 <= n < 10 for n in observed.values()),
            "Review close observations",
        )
        details["close" if case == "forms" else "return"] = observed
    return state, details


def run(args):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Private Python lab required")
    matrix = args.matrix.resolve(strict=True)
    root = args.output.absolute()
    browsers = args.browsers.resolve(strict=True)
    require(
        root == root.resolve() and root.is_relative_to(ROOT / ".local") and not root.is_relative_to(matrix),
        "New private evidence directory required",
    )
    keys = selection(args.groups, args.cases, args.views)
    require(not args.observe_forms or args.cases == ["forms"], "Observe forms in their own attempt")
    root.mkdir(mode=0o700)
    journal = Journal(root, keys)
    journal.data["tools"] = {
        p.name: digest(p) for p in [Path(__file__), *(Path(__file__).with_name(k) for k in FIXTURES)]
    }
    journal.save("running")
    try:
        pins, _ = reviewed(["management"])
        source = context(matrix, pins)
        journal.data.update(batch=source[0]["batch"], pins=pins)
        for web in ("AC", "BD"):
            jobs = [key for key in keys if key[0] in web]
            if not jobs:
                continue
            base = jobs[0][0]
            original, selected = checked_group(matrix, source, base)
            journal.phase = "prepare-" + base
            journal.save("running")
            with TemporaryDirectory(dir=root) as tmp:
                src = stage(Path(tmp), matrix, source[0], original, pins[BE], base, browsers)
                if args.observe_forms:
                    journal.data["observeForms"] = observe_forms(src)
                dist = src / "frontend/dist"
                require(manifest(dist)["sha256"] == selected["frontendSha256"], "Different Web")
                public = tls_files(dist)
                for key in jobs:
                    group = key[0]
                    target, proof = checked_group(matrix, source, group)
                    program = target / "backend/codex-rc"
                    require(proof["frontendSha256"] == selected["frontendSha256"], "Different embedded Web")
                    journal.data["groups"][group] = {
                        k: proof[k] for k in ("run", "binarySha256", "frontendSha256")
                    }
                    journal.phase = "browser"
                    journal.save("running")
                    journal.emit(key, "started")
                    code, out, err = launch(src, root, program, browsers, key)
                    require(digest(program) == proof["binarySha256"], "Program changed")
                    state, details = collect(code, out, err, proof, public, key)
                    journal.emit(key, state, **details)
                    print(
                        *key,
                        state,
                        details["exit"],
                        details.get("failure"),
                        details.get("line"),
                        details["native"],
                        flush=True,
                    )
    except BaseException:
        journal.finish(interrupted=True)
        raise
    journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", choices=list("ABCD"), nargs="+", required=True)
    parser.add_argument("--cases", choices=CASES, nargs="+", required=True)
    parser.add_argument("--views", choices=["desktop", "touch"], nargs="+", default=["desktop"])
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--observe-forms", action="store_true")
    raise SystemExit(run(parser.parse_args()))
