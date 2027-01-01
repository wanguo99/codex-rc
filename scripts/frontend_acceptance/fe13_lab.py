"""Prepare an immutable Git input and a private A/B lab for frontend and Python probes.

The frontend selected for a run is the lab's only frontend/. Historical paths
are resolved using a separately validated snapshot, never the other Web tree.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from fe13_history import BASE
from fe13_inventory import checkout_inventory
from pair_evidence import resources

ROOT = Path(__file__).resolve().parents[2]
MATRIX = "83c6b6f00db62c3a27a66f4dfde7117f82c5dd0f600fbfa18c152cfbd88606d9"
FOLDERS = ("backend", "tests", "scripts", "docs")
WEBS = {"origin": "frontend", "rust": "rust-frontend"}
PAIRS = {
    "plans": "fe13_plan_pair.py",
    "plan-keyboard": "fe13_plan_keyboard_pair.py",
    "plan-refusal": "fe13_plan_refusal_pair.py",
    "receipt-guard": "fe13_receipt_guard_pair.py",
    "menus": "fe13_menus_pair.py",
    "layout": "fe12_appearance_pair.py",
    "paging": "fe13_paging_pair.py",
    "prompts": "fe13_prompt_pair.py",
    "detached": "fe13_detached_pair.py",
    "binding": "fe13_binding_pair.py",
    "binding-exit": "fe13_binding_exit.py",
    "account-change": "fe13_account_change_pair.py",
    "reads": "fe13_reads_pair.py",
    "blank": "fe13_blank_pair.py",
    "quota-navigation": "fe13_quota_navigation_pair.py",
    "peer-settings": "fe13_peer_settings.py",
    "preferences": "fe13_preference_pair.py",
    "order-slots": "fe13_order_slots.py",
    "order-seen": "fe13_order_seen.py",
    "status": "fe13_status_pair.py",
    "status-unavailable": "fe13_status_unavailable_pair.py",
    "settings-focus": "fe13_settings_focus_pair.py",
    "upload-catalog": "fe13_upload_catalog_pair.py",
    "upload-expiry": "fe13_upload_expiry_pair.py",
    "lifecycle": "fe13_lifecycle_pair.py",
    "goal-scope": "fe13_goal_scope_pair.py",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def revision(*args):
    return git("rev-parse", "--verify", *args).decode().strip()


def export(sha, target, paths):
    with subprocess.Popen(["git", "archive", sha, *paths], cwd=ROOT, stdout=subprocess.PIPE) as source:
        subprocess.run(["tar", "-xf", "-", "-C", target], stdin=source.stdout, check=True)
        check(source.wait() == 0, "Bad source archive")


def ledger(lab):
    path = lab / ".local/fe13-history.jsonl"
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == MATRIX, "Different historical cases")
    return [json.loads(line) for line in raw.splitlines()]


def inputs(commit, web):
    check(
        re.fullmatch("[a-f0-9]{40}", commit) and revision(commit + "^{commit}") == commit,
        "Expected full commit",
    )
    source = WEBS[web]
    origin = checkout_inventory(commit)
    return source_record(commit, web, origin, revision(f"{commit}:{source}"), revision(f"{commit}:backend"))


def source_record(commit, web, origin, tree, backend_tree):
    """Describe one selection. The caller establishes the provenance of the tree IDs."""
    return dict(
        checkout=commit,
        backend=origin,
        frontend=origin if web == "origin" else commit,
        group="AB"[web == "rust"],
        source=WEBS[web],
        tree=tree,
        backendTree=backend_tree,
        matrix=BASE,
        matrixSha256=MATRIX,
    )


def verify_projection(lab, info):
    source = info["source"]
    entries = git("ls-tree", "-rz", info["checkout"], "--", *FOLDERS, source)
    tracked = set()
    for line in entries.split(b"\0"):
        if not line:
            continue
        attrs, name = line.split(b"\t", 1)
        mode, kind, oid = attrs.decode().split()
        path = Path(name.decode())
        if path.parts[0] == source:
            path = Path("frontend") / path.relative_to(source)
        file = lab / path
        check(
            kind == "blob"
            and mode in ("100644", "100755")
            and not file.is_symlink()
            and file.is_file()
            and bool(file.stat().st_mode & 0o111) == (mode == "100755"),
            f"Unexpected path: {path}",
        )
        data = file.read_bytes()
        actual = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        check(oid == actual, f"File changed: {path}")
        tracked.add(path)
    check(tracked, "No tracked inputs")
    for folder in (*FOLDERS, "frontend"):
        for root, directories, files in os.walk(lab / folder):
            current = Path(root).relative_to(lab)
            if current == Path("frontend"):
                directories[:] = [n for n in directories if n not in ("dist", "node_modules", ".vite")]
            check(
                not any((lab / current / d).is_symlink() for d in directories), f"Linked directory: {current}"
            )
            for filename in files:
                path = current / filename
                check(path in tracked, f"Untracked input: {path}")


def prepare(lab, web, commit):
    info = inputs(commit, web)
    lab.mkdir(parents=True, mode=0o700)
    local = lab / ".local"
    local.mkdir()
    export(commit, lab, (*FOLDERS, info["source"]))
    if web == "rust":
        (lab / info["source"]).rename(lab / "frontend")
    # Rebuild the complete, frozen FE0-10 case list with its original input
    # coordinates. This is only a selection index. No result is carried forward.
    with TemporaryDirectory(dir=local) as temp:
        export(BASE, temp, ())
        with (local / "fe13-history.jsonl").open("xb") as out:
            subprocess.run(
                [sys.executable, "-B", "scripts/frontend_acceptance/matrix.py", "--jsonl"],
                cwd=temp,
                stdout=out,
                check=True,
                env=os.environ | {"PYTHONHASHSEED": "0"},
            )
    ledger(lab)
    for args in (
        ["ci", "--prefer-offline", "--no-audit", "--no-fund"],
        ["run", "build"],
        ["run", "quality:budget"],
    ):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("VITE_", "CODEX_RC_", "RC_"))}
        subprocess.run(["npm", "--prefix", "frontend", *args], cwd=lab, check=True, env=env)
    verify_projection(lab, info)
    info.update(resources(lab / "frontend/dist"))
    with (lab / "fe13-source.json").open("x") as out:
        json.dump(info, out, sort_keys=True, indent=2)
    return info


def verify(lab):
    info = json.loads((lab / "fe13-source.json").read_bytes())
    expected = inputs(info["checkout"], {"A": "origin", "B": "rust"}[info["group"]])
    check(info == expected | resources(lab / "frontend/dist"), "Different candidate or static files")
    ledger(lab)
    verify_projection(lab, info)
    return info


def run(lab, suite, args):
    info = verify(lab)
    if suite == "browser":
        check(not any(s.startswith("--frontend") for s in args), "Frontend is fixed when preparing the lab")
        script = "run_browser.py"
        flags = ["--fe13", "--frontend", str(lab / "frontend")]
    elif suite in PAIRS:
        script = PAIRS[suite]
        flags = []
        check(not any(s.startswith("--rust") for s in args), "A/B labs are Python only")
    else:
        script = "fe11_services.py"
        flags = [info["group"]]
    temp = lab / ".local/tmp"
    temp.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CODEX_RC_", "RC_", "PYTHONOPTIMIZE"))}
    env.update(
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
        TMPDIR=str(temp),
        PATH=str(Path(sys.executable).parent) + os.pathsep + env["PATH"],
    )
    command = [sys.executable, "-B", "scripts/frontend_acceptance/" + script, *flags, *args]
    try:
        subprocess.run(command, cwd=lab, env=env, check=True)
    finally:
        check(verify(lab) == info, "Source changed during run")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lab", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    create = actions.add_parser("prepare")
    create.add_argument("--frontend", choices=WEBS, required=True)
    create.add_argument("--commit", required=True)
    for name in ("verify", "browser", "services", *PAIRS):
        actions.add_parser(name, add_help=False)
    args, extra = parser.parse_known_args()
    lab = args.lab.resolve()
    check(__debug__ and os.geteuid() != 0, "Use an unprivileged interpreter with assertions enabled")
    check(lab.is_relative_to(ROOT / ".local") and lab != ROOT / ".local", "Use a new lab under .local/")
    if args.action in ("prepare", "verify") and extra:
        parser.error("Unexpected arguments")
    if args.action == "prepare":
        info = prepare(lab, args.frontend, args.commit)
    elif args.action == "verify":
        info = verify(lab)
    else:
        info = run(lab, args.action, extra)
    print(json.dumps(info, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
