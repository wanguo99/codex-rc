"""Run private Linux update rehearsals in their own read-only, network-none containers.

python -IB scripts/test_rust_switch.py PREVIOUS_EXE
python -IB scripts/test_rust_switch.py PREVIOUS_EXE --case enrollment
python -IB scripts/test_rust_switch.py PREVIOUS_EXE SIGNED_DIRECTORY LOCAL_PUBLIC_KEY --case all
One argument exercises the installed service only. Three arguments default to manual local installation.
The enrollment case needs no signed package. It revokes both checks before the explicit worker invocation.
The full run includes lifecycle, enrollment and all signed cases, including revoke-running.
Use --case faults for the additional publication checks or --case baseline for the original eight.
Use --case replacements to run only new-replaced and old-replaced with the signed inputs.
The in-flight and waiting cases require the offline Python 3.13 .venv for a synthetic SSH peer.
Use --dist .local/verify/src/frontend/dist to mount a separate build read-only without copying it.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
from uuid import uuid4

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import rust_switch_fixture as fx
import rust_switch_faults as faults
from rust_switch_fixture import Failure, check, private_json

STEM = "codex-rc-rust-linux-amd64"
ARCHIVE = STEM + ".tar.gz"
MANIFEST = STEM + ".json"
SIGNATURE = MANIFEST + ".sig"
MATERIALS = (ARCHIVE, "SHA256SUMS", MANIFEST, SIGNATURE)
UPDATES = "admin/updates"
UNSIGNED = ("lifecycle", "enrollment")
BASELINE = (*UNSIGNED, "check", "revoked", "revoke-running", "tampered", "rollback", "install")
SCHEDULED = ("automatic", "automatic-revoked")
CASES = (*BASELINE, *faults.CASES, *SCHEDULED, "journal")
SUITES = {
    "all": CASES,
    "schedule": SCHEDULED,
    "baseline": BASELINE,
    "faults": faults.CASES,
    "replacements": faults.REPLACEMENTS,
}

# Only the launcher runs on the host. All data, units, service processes and
# control requests live in the disposable container. Mount only the selected inputs.
RUN = r"""
cd "$1/.."
set -euo pipefail
umask 077
name=$2
case_name=$3
previous=$4
dist=$5
shift 5
scratch=$(mktemp -d "$TMPDIR/switch-test.XXXXXXXX")
cleanup() {
    if [[ -s $scratch/cid ]]; then
        docker rm --force "$(cat "$scratch/cid")" >/dev/null 2>&1 || true
    fi
    rm -r -- "$scratch"
}
trap cleanup EXIT
mkdir -p "$scratch"/{home,tmp,cache,docker,run/{home,cache,run,tmp}}
export TMPDIR="$scratch/tmp" TMP="$scratch/tmp" TEMP="$scratch/tmp"
export HOME="$scratch/home" XDG_CACHE_HOME="$scratch/cache" DOCKER_CONFIG="$scratch/docker"
install -m 700 scripts/rust_switch_fixture.py "$scratch/systemctl"
printf 'root:x:0:0:root:/root:/bin/bash\nfixture:x:%s:%s:fixture:/r/home:/bin/bash\n' \
    "$(id -u)" "$(id -g)" > "$scratch/passwd"
img=$(docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0)
mounts=()
if [[ $case_name == in-flight || $case_name == waiting ]]; then
    # A synthetic SSH user distinct from the unprivileged service owner.
    [[ -d .venv/lib/python3.13/site-packages ]] || { echo "Missing Python 3.13 fixture dependencies." >&2; exit 2; }
    target_uid=65534
    if [[ $(id -u) == "$target_uid" ]]; then target_uid=65533; fi
    printf 'nobody:x:%s:%s:target:/home/nobody:/bin/false\n' "$target_uid" "$target_uid" >> "$scratch/passwd"
    mounts+=(
      --mount "type=bind,src=$PWD/scripts/rust_switch_live.py,dst=/work/rust_switch_live.py,readonly"
      --mount "type=bind,src=$PWD/scripts/rust_fixture.py,dst=/work/rust_fixture.py,readonly"
      --mount "type=bind,src=$(realpath .venv/lib/python3.13/site-packages),dst=/deps,readonly"
    )
fi
if [[ -n $dist ]]; then
    mounts+=(--mount "type=bind,src=$dist,dst=/work/src/frontend/dist,readonly" -e SWITCH_HAS_DIST=1)
fi
if [[ $case_name != lifecycle && $case_name != enrollment ]]; then
    mounts+=(--mount "type=bind,src=$1,dst=/inputs/fixture.pem,readonly")
    shift
    for path in "$@"; do
        mounts+=(--mount "type=bind,src=$path,dst=/inputs/signed/$(basename "$path"),readonly")
    done
fi
docker run --rm --pull never --network none --read-only --name "$name" --hostname "$name" \
    --cidfile "$scratch/cid" --user "$(id -u):$(id -g)" --security-opt=no-new-privileges --cap-drop=ALL \
    --mount "type=bind,src=$scratch/run,dst=/r" --mount "type=bind,src=$scratch/passwd,dst=/etc/passwd,readonly" \
    --mount "type=bind,src=$scratch/systemctl,dst=/usr/bin/systemctl,readonly" \
    --mount "type=bind,src=$scratch/systemctl,dst=/usr/bin/journalctl,readonly" \
    --mount "type=bind,src=$PWD/scripts/rust_switch_fixture.py,dst=/work/rust_switch_fixture.py,readonly" \
    --mount "type=bind,src=$PWD/scripts/rust_switch_faults.py,dst=/work/rust_switch_faults.py,readonly" \
    --mount "type=bind,src=$PWD/scripts/rust_switch_schedule.py,dst=/work/rust_switch_schedule.py,readonly" \
    --mount "type=bind,src=$PWD/scripts/test_rust_switch.py,dst=/work/test_rust_switch.py,readonly" \
    --mount "type=bind,src=$previous,dst=/inputs/previous,readonly" "${mounts[@]}" \
    -e HOME=/r/home -e TMPDIR=/r/tmp -e TMP=/r/tmp -e TEMP=/r/tmp -e SQLITE_TMPDIR=/r/tmp \
    -e XDG_CACHE_HOME=/r/cache -e XDG_CONFIG_HOME=/r/home/.config -e XDG_RUNTIME_DIR=/r/run \
    -w /work "$img" /opt/python/bin/python3 -IB /work/test_rust_switch.py --inside "$case_name"
"""


def input_file(path):
    path = path.absolute()
    check(
        path.resolve(strict=True) == path
        and stat.S_ISREG(path.lstat().st_mode)
        and not path.is_relative_to("/tmp")
        and not any(c in str(path) for c in (",", "\n", '"')),
        "expected a regular read-only input",
    )
    return path


def launch(args):
    scratch = Path(os.environ["TMPDIR"])
    check(
        scratch.is_relative_to("/builder/RAN")
        and scratch.resolve(strict=True) == scratch
        and all(os.environ.get(name) == str(scratch) for name in ("TMP", "TEMP"))
        and os.geteuid() != 0,
        "export the private builder TMPDIR, TMP and TEMP before running",
    )
    previous = input_file(args.previous)
    signed = args.signed is not None
    check(signed == (args.key is not None), "provide both signed directory and local public key")
    case = args.case or ("install" if signed else "lifecycle")
    check(case in UNSIGNED or signed, "the selected scenario needs signed material")
    materials = []
    if signed:
        materials = [input_file(args.key), *(input_file(args.signed / name) for name in MATERIALS)]
    # Resolve --dist from the caller's cwd before the launcher changes directory.
    # Packaged binaries also run without an unpacked frontend.
    dist = args.dist
    if dist is None and not signed and (SCRIPTS.parent / "frontend/dist").is_dir():
        dist = SCRIPTS.parent / "frontend/dist"
    if dist is not None:
        check((dist / "index.html").is_file(), "expected --dist to contain index.html")
        dist = input_file(dist / "index.html").parent
    cases = SUITES.get(case, [case])
    failed = False
    for current in cases:
        name = "rc-switch-" + secrets.token_hex(8)
        result = subprocess.run(
            ["bash", "-euc", RUN, "switch", SCRIPTS, name, current, previous, dist or "", *materials],
            stdin=subprocess.DEVNULL,
        )
        failed |= result.returncode != 0
    return int(failed)


def package_identity():
    result = fx.command([fx.EXE, "--package-info"])
    check(result.returncode == 0 and not result.stderr, "expected a packaged executable")
    info = json.loads(result.stdout)
    return info["commit"], hashlib.sha256(result.stdout).hexdigest()


def publisher(old):
    key = fx.BINDINGS / "fixture.pem"
    source = fx.BINDINGS / "fixture.source"
    with (fx.INPUTS / "fixture.pem").open("rb") as stream:
        check(stream.readline(96).strip() == b"-----BEGIN PUBLIC KEY-----", "public key PEM required")
    fx.copy_input(fx.INPUTS / "fixture.pem", key)
    source.write_bytes(bytes(fx.INBOX))
    fx.private(source, 0o600)
    for name in MATERIALS:
        fx.copy_input(fx.INPUTS / "signed" / name, fx.INBOX / name)
    check({p.name for p in fx.INBOX.iterdir()} == set(MATERIALS), "unexpected inbox contents")
    manifest = fx.INBOX / MANIFEST
    signature = fx.INBOX / SIGNATURE
    archive = fx.INBOX / ARCHIVE
    # Verify the fixture itself before submitting a job. The real owner worker
    # must independently verify it again, including after a post-queue change.
    fx.openssl(
        "pkeyutl", "-verify", "-pubin", "-inkey", key, "-rawin", "-in", manifest, "-sigfile", signature
    )
    signed = private_json(manifest)
    commit, metadata = package_identity()
    check(
        signed["format"] == 2
        and signed["runtime"] == "rust"
        and signed["platform"] == "linux-amd64"
        and signed["channel"] == "private"
        and signed["tag"] is None
        and re.fullmatch("[0-9a-f]{40}", signed["commit"])
        and signed["commit"] != commit
        and signed["previous"] == commit
        and signed["previousBinary"] == old
        and signed["previousPackageInfoSha256"] == metadata
        and re.fullmatch("[0-9a-f]{64}", signed["binary"])
        and signed["binary"] != old
        and signed["size"] == archive.stat().st_size
        and signed["sha256"] == fx.digest(archive)
        and (fx.INBOX / "SHA256SUMS").read_bytes() == f"{signed['sha256']}  {ARCHIVE}\n".encode(),
        "signed update does not match this installation",
    )
    return signed


def enroll(admin, controller, *, enable):
    units = fx.USER_UNITS if enable else fx.UNITS
    fx.private(units, 0o700)
    result = fx.command(
        [
            fx.EXE,
            "--install-github-update",
            "--root",
            fx.ROOT,
            "--unit-dir",
            units,
            "--admin",
            "admin",
            "--local-publisher",
            "fixture",
            *(["--enable"] if enable else []),
        ]
    )
    controller.healthy()
    check(result.returncode == 0, "owner enrollment failed")
    receipt = json.loads(result.stdout)
    check(
        receipt["administrators"] == 1 and receipt["localAvailable"] and receipt["timerEnabled"] is enable,
        "unexpected enrollment receipt",
    )
    check(
        (controller.reloads, controller.enables, controller.wakes) == (int(enable), int(enable), 0),
        "unexpected timer registration or worker wake-up",
    )
    for suffix in ("service", "timer"):
        fx.private(units / f"codex-rc-rust-update.{suffix}", 0o600)
    policy = private_json(fx.STATE / "update-policy.json")
    check(
        policy["admins"] == [admin.get("auth/session")["user"]["id"]]
        and policy.get("timerEnabled", False) is enable,
        "different enrolled administrator or timer authorization",
    )
    status = admin.get(UPDATES)
    check(
        status["managed"] and status["localAvailable"] and status["state"] == "idle", "local source missing"
    )


def check_only(controller, signed, old, report):
    """Compare only owner receipts and installation identity, excluding live Web access times."""

    def snapshot():
        return (
            controller.pid(),
            len(controller.starts),
            controller.stops,
            controller.wakes,
            controller.reloads,
            controller.enables,
            fx.digest(fx.EXE),
            *(fx.digest(fx.STATE / f"update-{name}.json") for name in ("policy", "cache", "job")),
        )

    before = snapshot()
    for phase, args, expected in (
        ("verify", ["verify-update", "--root", fx.ROOT], "verified"),
        ("publish", ["publish-local", "--publisher", "fixture", "--check-only"], "checked"),
    ):
        reads = controller.shows.copy()
        result = fx.command([fx.EXE, *args], timeout=120)
        controller.healthy()
        rust = controller.shows[fx.SERVICE] - reads[fx.SERVICE]
        frpc = controller.shows[fx.FRPC] - reads[fx.FRPC]
        report[phase] = {"exit": result.returncode, "rustShows": rust, "frpcShows": frpc}
        check(result.returncode == 0 and result.stdout, f"{phase} check-only command failed")
        receipt = json.loads(result.stdout)
        check(
            receipt["state"] == expected and receipt["commit"] == signed["commit"],
            f"{phase} did not verify the selected commit",
        )
        report[phase]["state"] = expected
        if phase == "verify":
            check(rust == frpc == 0, "verify-update touched service control")
        else:
            check(rust > 0 and frpc > 0, "publish-local did not check both units")
        check(snapshot() == before, f"{phase} changed installation or update state")
        controller.assert_live(old)


def queue(admin, controller, target=None, *, enabled=True):
    action = "check" if target is None else "install"
    pending = {"action": action, "operationId": str(uuid4()), "target": target}
    expected_wakes = controller.wakes + int(enabled)
    queued = admin.post(UPDATES, pending, expected=202)
    check(
        queued["state"] == "queued" and queued["operationId"] == pending["operationId"],
        f"{action} not queued",
    )
    controller.wake_count(expected_wakes)
    # Replaying the same authorized request must not create a second worker.
    repeated = admin.post(UPDATES, pending, expected=202)
    check(repeated["operationId"] == pending["operationId"] and repeated["state"] == "queued", "queue replay")
    job = private_json(fx.STATE / "update-job.json")
    check(
        job["id"] == pending["operationId"]
        and job["state"] == "queued"
        and job["action"] == action
        and job.get("target") == target,
        "wake advanced or replaced the pending job",
    )
    controller.wake_count(expected_wakes)
    return pending["operationId"]


def worker(controller, operation, expected, report, stage):
    result = fx.command([fx.EXE, "update-worker", "--root", fx.ROOT], timeout=240)
    report[stage + "Exit"] = result.returncode
    controller.healthy()
    # A successfully invoked worker can report a business failure with exit 0.
    job = private_json(fx.STATE / "update-job.json")
    report[stage + "MailboxState"] = job["state"]
    report[stage + "ErrorRecorded"] = bool(job.get("error"))
    check(result.stdout, f"{stage} worker produced no JSON receipt")
    receipt = json.loads(result.stdout)
    outcome = receipt["state"]
    check(outcome in ("completed", "failed", "rolledBack"), "unexpected worker result")
    report[stage + "State"] = outcome
    check(receipt["operationId"] == operation, "worker claimed another job")
    check(job["id"] == operation and job["state"] == outcome, "worker receipt differs from mailbox")
    if job.get("error"):
        report[stage + "AuthorizationError"] = "授权" in str(job["error"])
    check(outcome == expected, f"unexpected {stage} outcome")
    if outcome == "completed":
        check(result.returncode == 0, "successful job with failing command")
    if outcome == "failed":
        check(job.get("error"), "missing business failure evidence")


def enrollment_case(controller, admin, password, old, report):
    # No publisher receives the test secret. Keep only the disposable public
    # binding, with an empty inbox, and revoke each queued check before claim.
    tool = "/usr/bin/openssl"
    pair = fx.command([tool, "genpkey", "-algorithm", "ED25519"])
    check(pair.returncode == 0, "temporary registration key failed")
    public = fx.command([tool, "pkey", "-pubout"], payload=pair.stdout)
    del pair
    check(public.returncode == 0, "temporary public key failed")
    (fx.BINDINGS / "fixture.pem").write_bytes(public.stdout)
    (fx.BINDINGS / "fixture.source").write_bytes(bytes(fx.INBOX))
    pid = controller.pid()
    for enabled in (False, True):
        stage = "enabled" if enabled else "disabled"
        enroll(admin, controller, enable=enabled)
        operation = queue(admin, controller, enabled=enabled)
        admin.logout()
        worker(controller, operation, "failed", report, stage)
        check(report[stage + "AuthorizationError"], "expected revoked check actor")
        controller.wake_count(int(enabled))
        report[stage + "Wakes"] = controller.wakes
        controller.live(old)
        check(controller.pid() == pid and not controller.stops, "revoked check changed service")
        if not enabled:
            admin.login(password)


def fault(case, controller, admin, operation, signed, report):
    if case == "revoked":
        admin.logout()
        report["loggedOutAt"] = "queued"
    elif case == "tampered":
        path = fx.INBOX / SIGNATURE
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        report["changedPrivateSignature"] = True
    elif case == "rollback":
        # A single failed start after the new file has actually been installed.
        # Only the digest from the verified manifest can trigger this failure.
        controller.refuse_once = signed["binary"]
    elif case == "revoke-running":
        # Revoke between claiming the install and the last authorization check.
        def during_show():
            job = private_json(fx.STATE / "update-job.json")
            check(job["id"] == operation, "unexpected operation during service check")
            if job["state"] in ("downloading", "verifying", "switching"):
                controller.on_service_show = None
                admin.logout()
                report["loggedOutAt"] = job["state"]

        controller.on_service_show = during_show


def probe(report, name):
    # Check the Rust TLS verifier before an update and after a process switch.
    # Python's successful login alone cannot establish rustls certificate acceptance.
    result = fx.command([fx.EXE, "-c", fx.CONFIG, "--probe-service"], timeout=60)
    check(result.returncode == 0, "installed native service probe failed")
    view = json.loads(result.stdout)
    check(
        view["status"] == "verified"
        and view["origins"] == 2
        and view["assetsPerOrigin"] > 0
        and view["anonymousTargets"] == 401
        and view["anonymousEvents"] == 403,
        "unexpected service probe evidence",
    )
    if report["case"] == "journal":
        summary = view.get("switchLog")
        check(
            result.stderr.splitlines()
            == [b"RC_SWITCH_LOG " + json.dumps(summary, separators=(",", ":"), ensure_ascii=False).encode()],
            "unexpected switch diagnostic output",
        )
        if name == "beforeProbe":
            check(summary == {"result": "unverified", "stage": "publication"}, "missing window certified")
        else:
            check(
                summary == {"result": "clean", "lines": 3, "diagnostics": {}}, "switch window did not verify"
            )
            events = fx.ROOT / "state/publish-events.log"
            fx.private(events, 0o600)
            rows = [json.loads(line) for line in events.read_bytes().splitlines()]
            check(
                len(rows) == 2
                and [row["result"] for row in rows] == ["started", "published"]
                and all(
                    set(row) == {"time", "kind", "result", "commit"}
                    and row["commit"] == report["targetCommit"]
                    and row["kind"] == "artifact"
                    for row in rows
                ),
                "wrong switch event pair",
            )
            # A true workload warning and a repeated cursor must stay distinct.
            row = json.loads(fx.RECORDS.read_bytes().splitlines()[-1])
            row.update(__CURSOR="pressure", MESSAGE="Workspace read failed status=429 limit=target")
            line = json.dumps(row).encode() + b"\n"
            with fx.RECORDS.open("ab") as stream:
                stream.write(line * 2)
            repeated = fx.command([fx.EXE, "-c", fx.CONFIG, "--probe-service"], timeout=60)
            check(
                repeated.returncode == 0
                and json.loads(repeated.stdout)["switchLog"]
                == {"result": "diagnostics", "lines": 4, "diagnostics": {"workspace_limit_target": 1}}
                and b"Workspace read" not in repeated.stdout + repeated.stderr,
                "switch log aggregation or redaction failed",
            )
            report["windowVerified"] = True
    report[name] = {
        field: view[field] for field in ("origins", "assetsPerOrigin", "anonymousTargets", "anonymousEvents")
    }


def check_replacement_report(case, report):
    prepared = case == "new-replaced"
    check(
        report["installState"] == report["installMailboxState"] == "failed"
        and report["pidChanged"]
        and report["journalRetained"]
        and report["oldRetained"]
        and report["newRetained"] is prepared
        and report["installedBinary"] == report["oldBinary" if prepared else "targetBinary"]
        and report["replacedProgram"] == (faults.NEW if prepared else faults.OLD).name
        and report["externalProgramPreserved"]
        and report["ownerChecksRefused"]
        and report["manualRecovery"],
        "incomplete same-content replacement evidence",
    )


def managed(case, controller, admin, password, old, report, live):
    signed = publisher(old)
    controller.allowed_binaries.add(signed["binary"])
    report.update(oldCommit=signed["previous"], targetCommit=signed["commit"], targetBinary=signed["binary"])
    original_pid = controller.pid()
    probe(report, "beforeProbe")
    if case == "predecessor":
        mismatches = faults.bind_predecessor(fx.INBOX / MANIFEST, fx.INBOX / SIGNATURE, signed)
    enroll(admin, controller, enable=False)
    report["disabledRegistration"] = {"reloads": controller.reloads, "enables": controller.enables}
    enroll(admin, controller, enable=True)
    if case == "predecessor":
        mismatches(controller, report)
    if case in SCHEDULED:
        import rust_switch_schedule

        return rust_switch_schedule.exercise(
            case, controller, admin, old, signed, report, private_json, queue, worker
        )
    check_only(controller, signed, old, report)
    operation = queue(admin, controller)
    worker(controller, operation, "completed", report, "check")
    controller.wake_count(1)
    view = admin.get(UPDATES)
    check(
        view["state"] == "completed"
        and view["operationId"] == operation
        and view["installable"] is True
        and view["source"] == "local"
        and view["localCommit"] == signed["commit"],
        "no matching local offer after check",
    )
    check(controller.pid() == original_pid and not controller.stops, "check changed the installed service")
    controller.live(old)
    report["localOffer"] = True
    if case in ("check", "predecessor"):
        faults.clean()
        admin.logout()
        return

    operation = queue(admin, controller, view["localCommit"])
    publication = faults.Publication(case, controller, operation, signed, fx.INBOX / MANIFEST, report)
    expected = publication.expected
    fault(case, controller, admin, operation, signed, report)
    reads = controller.shows.copy()
    try:
        with publication.observe(live, admin):
            worker(controller, operation, expected, report, "install")
    finally:
        controller.on_service_show = None
        report.update(
            workerServiceShows=controller.shows[fx.SERVICE] - reads[fx.SERVICE],
            workerFrpcShows=controller.shows[fx.FRPC] - reads[fx.FRPC],
            pidChanged=controller.pid() != original_pid,
            installedBinary=fx.digest(fx.EXE) if fx.EXE.is_file() else None,
            journalRetained=faults.JOURNAL.is_file(),
            oldRetained=faults.OLD.is_file(),
            newRetained=faults.NEW.is_file(),
        )
    controller.wake_count(2)
    publication.finish()
    if case in faults.MANUAL:
        if case in faults.REPLACEMENTS:
            check_replacement_report(case, report)
        controller.show(fx.SERVICE, 0)
        controller.show(fx.FRPC, fx.FRPC_PID)
        return
    current = old
    identity = signed["previous"], signed["previousPackageInfoSha256"]
    if expected == "completed":
        current = signed["binary"]
        identity = signed["commit"], signed["packageInfoSha256"]
        check(controller.starts == [old, current] and not controller.rejected, "new binary was not started")
    elif expected == "rolledBack":
        refused = [] if case in faults.EARLY_ROLLBACK else [signed["binary"]]
        check(
            controller.rejected == refused and controller.starts == [old, old],
            "rollback did not restore the original service",
        )
    else:
        check(not controller.rejected and controller.starts == [old], "failed request started a program")
        if case in ("revoked", "revoke-running"):
            check(report.get("installAuthorizationError"), "expected an authorization failure")
        if case == "revoke-running":
            check("loggedOutAt" in report, "worker never reached the running authorization hook")
    check(
        report["pidChanged"] == (expected != "failed") and controller.stops == int(expected != "failed"),
        "unexpected stop or restart",
    )
    controller.live(current)
    check(package_identity() == identity, "active release differs from worker receipt")
    if report["pidChanged"]:
        probe(report, "afterProbe")
    web = fx.Web(controller.port)
    web.login(password)
    status = web.get(UPDATES)
    check(status["state"] == expected and status["operationId"] == operation, "wrong final Web state")
    web.logout()
    report.update(relogin=True, finalWebState=expected, packageVerified=True)


def lifecycle(controller, password, old, report):
    pid = controller.pid()
    controller.control(fx.WAKE)
    controller.wake_count(1)
    check(not (fx.STATE / "update-job.json").exists(), "mock wake created an update job")
    controller.control(fx.STOP)
    controller.show(fx.SERVICE, 0)
    controller.show(fx.FRPC, fx.FRPC_PID)
    controller.control(fx.START)
    controller.live(old)
    check(controller.pid() != pid and controller.starts == [old, old], "missing independent restart")
    web = fx.Web(controller.port)
    web.login(password)
    web.logout()
    report.update(restarted=True, relogin=True)


def inside(case, live=None):
    port = fx.install()
    if live is not None:
        live.configure()
    old = fx.digest(fx.EXE)
    report = {"case": case, "passed": False, "oldBinary": old}
    if os.environ.get("SWITCH_HAS_DIST") == "1":
        dist = Path("/work/src/frontend/dist")
        check(
            dist.is_mount() and os.statvfs(dist).f_flag & os.ST_RDONLY and (dist / "index.html").is_file(),
            "expected a read-only frontend dist mount",
        )
        report["distReadOnly"] = True
    with fx.supervisor(port) as controller:
        try:
            controller.show(fx.SERVICE, 0)
            controller.show(fx.FRPC, fx.FRPC_PID)
            controller.control(fx.START)
            controller.live(old)
            admin = fx.Web(port)
            password = admin.login(controller.initial, initial=True)
            controller.initial = None
            report.update(login=True, passwordRotated=True)
            if case == "lifecycle":
                admin.logout()
                lifecycle(controller, password, old, report)
            elif case == "enrollment":
                enrollment_case(controller, admin, password, old, report)
            else:
                controller.record = case == "journal"
                managed(
                    "install" if controller.record else case, controller, admin, password, old, report, live
                )
            if case != "lifecycle":
                check((controller.reloads, controller.enables) == (1, 1), "extra timer changes")
            controller.control(fx.STOP)
            controller.show(fx.SERVICE, 0)
            controller.show(fx.FRPC, fx.FRPC_PID)
            report["passed"] = True
        finally:
            report.update(
                starts=len(controller.starts),
                stops=controller.stops,
                wakeups=controller.wakes,
                daemonReloads=controller.reloads,
                timerEnables=controller.enables,
                rejectedStarts=len(controller.rejected),
                rustShows=controller.shows[fx.SERVICE],
                frpcShows=controller.shows[fx.FRPC],
            )
            print(json.dumps(report, sort_keys=True), flush=True)
    return 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        check(sys.argv[2] in CASES, "unknown container case")
        if sys.argv[2] in faults.BUSY:
            fx.isolated()
            sys.path.append("/deps")
            import rust_switch_live

            return rust_switch_live.exercise(sys.argv[2], inside)
        return inside(sys.argv[2])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("previous", metavar="PREVIOUS_EXE", type=Path)
    parser.add_argument("signed", metavar="SIGNED_DIRECTORY", type=Path, nargs="?")
    parser.add_argument("key", metavar="LOCAL_PUBLIC_KEY", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, metavar="DIR", help="mount an existing frontend build read-only")
    parser.add_argument("--case", choices=(*CASES, *SUITES))
    return launch(parser.parse_args())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failure as exc:
        sys.exit(f"Switch fixture rejected. {exc}")
    except Exception as exc:
        sys.exit(f"Switch fixture failed ({type(exc).__name__}).")
