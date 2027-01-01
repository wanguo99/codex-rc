"""Run the Rust candidate matrix in independent loopback namespaces.

Use a new results directory for each attempt. A failure leaves its original
log intact and never produces a substitute capture. Scripts that need Docker
or a custom passwd file provide their own isolation.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import file_digest
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic

from rust_build_source import MATRIX_FILES, matrix_option, matrix_package

ROOT = Path(__file__).resolve().parent.parent
SUITES = """
extended_window durable_recovery recovery_schedule retry_authority active_catalog start_claim
workspace_frames history_pressure recovery_transaction recovery_pause extended_recovery
recovery_browser input_browser windows_fixture macos_fixture first_use push_delivery self_socket
order_publication order_sync order_filter order_keys order_seen goal_start plan_release release_scan
attachment_order capabilities usage plan_tool task_progress goal_files goal_replace goal_usage
plan_history plan_review collaboration adoption first_mode release_check live_reconnect
reading_position project_boundary dismissal_replay async_cards workspace_presence history_cache models
account_budgets login_guards auth registration reset_races recovery_proofs tickets startup http limits
deployment installed assets diagnostics notice shutdown lifecycle roles admin_cli audit offboard
accounts bindings revocation device_switch online login reads shared_reads scopes visible admission
delivery write_queue final_guard write_phases control history confirmation storage_faults receipt_races
intent crash maintenance late history_browser p0_routes read_samples connection_verify transport_start
credential_setup target_admission connection_capacity target_browser connection_status key_limits
target_requests catalog_probe native_identity account_transition vault target_sources history_channel
connection_retire connection_stop disconnect_browser saved manual_stop target_policy connection_reuse
approval_browser target_claim dedicated saved_selection rotation target_enrollment restore_triggers
reconnect_browser recovery_start recovery_policy start_permission catalog_admission catalog_allowlist
catalog_blank catalog_attachment attachment_patches scan_supervision catalog_pages catalog_browser
workspace_selection workspace_events live_scope serial_messages live_shutdown search_bounds
search_edges history_pages history_warm history_projection item_detail history_anchors
history_continuation history_overlay history_merge live_delta history_prefetch history_reader
live_projection live_negotiation live_predecessors history_deltas history_trim history_retry
approval_recovery child_approvals directory_admission management management49 media49 p3_writes
pending_revisions preflight loss_admission appearance_browser appearance_panel chat_controls cleanup_shutdown
menu_sync mute_sync notifications order order_conflicts order_revocation order_wait preference_cleanup
preference_latency preference_wait preferences proposal_pages session_menus terminal terminal_browser
terminal_input terminal_observations terminal_poll terminal_slots terminal_transport order_receipts
fleet_diagnostics update_access update_browser browser_receipts doctor service_exit key_status backup_keys
update_jobs runtime_metrics online_backup web_rotation prepare_upgrade upgrade_cli reconciliation managed_updates package_info
prompts prompt_browser prompt_draft transfer upgrade_rehearsal legacy_auth update_binding stage_restore restore_cleanup restore_reconciliation restore_race python_import vault_rotation vault_restart update_polling
v2_contract public_assets portable_updates monitor_report update_flows platform_package soak
""".split()
SELF_ISOLATED = {
    "windows_fixture",
    "macos_fixture",
    "first_use",
    "push_delivery",
    "self_socket",
    "update_flows",
    "update_polling",
    "update_binding",
    "platform_package",
    "soak",
}
OPTIONS = {
    "platform_package": ["--browser"],
    "target_requests": ["--handoff"],
    "target_policy": ["--claim"],
    "rotation": ["--promote"],
    "start_claim": ["--case", "guard", "--case", "restart", "--case", "stable"],
    "active_catalog": ["--diagnostics"],
    "scan_supervision": ["--diagnostics"],
}


def run(name, binary, frontend, browsers, output, matrix_source=None):
    start = monotonic()
    with tempfile.TemporaryDirectory() as private:
        scratch = Path(private)
        home = scratch / "home"
        home.mkdir(mode=0o700)
        env = dict(
            PATH=os.defpath,
            LANG="C.UTF-8",
            HOME=str(home),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=os.pathsep.join(str(ROOT / p) for p in ("backend", "tests", "scripts")),
            PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        )
        scratch_tmp = scratch / "scratch"
        scratch_tmp.mkdir(mode=0o700)
        empty = scratch / "empty"
        empty.mkdir(mode=0o700)
        temp = str(scratch_tmp) if name in SELF_ISOLATED else "/r"
        env.update(TMPDIR=temp, TMP=temp, TEMP=temp)
        capture = scratch / "result.json"
        prefix = []
        if name not in SELF_ISOLATED:
            # The source and browser cache stay read-only. Each child has
            # its own network namespace, scratch, SQLite stores, home and ports.
            prefix = ["bwrap", "--die-with-parent", "--unshare-net"]
            for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT):
                prefix.extend(["--ro-bind", path, path])
            prefix.extend(
                [
                    "--tmpfs",
                    "/etc/ssh",
                    "--dev",
                    "/dev",
                    "--proc",
                    "/proc",
                    "--ro-bind",
                    empty,
                    "/tmp",
                    "--bind",
                    scratch_tmp,
                    "/r",
                    "--ro-bind",
                    binary,
                    binary,
                    "--ro-bind",
                    browsers,
                    browsers,
                    "--ro-bind",
                    frontend,
                    ROOT / "frontend",
                    "--bind",
                    scratch,
                    scratch,
                    "--chdir",
                    ROOT,
                ]
            )
            if matrix_source and name == "package_info":
                for filename in MATRIX_FILES:
                    path = binary.with_name(filename)
                    prefix.extend(["--ro-bind", path, path])
            prefix.append("--")
            frontend = ROOT / "frontend"
        args = [binary]
        if name in {"accounts", "tickets"}:
            args.insert(0, "--binary")
        if name not in {"audit", "reads", "startup"}:
            args.extend(["--dist", frontend / "dist"])
        args.extend(OPTIONS.get(name, ()))
        if matrix_source and name in {"package_info", "platform_package"}:
            args.extend(["--matrix-source", *matrix_source])
        command = [
            *prefix,
            sys.executable,
            "-B",
            "scripts/rust_matrix.py",
            "capture",
            "--output",
            capture,
            "--",
            f"scripts/test_rust_{name}.py",
            *args,
        ]
        with (output / f"{name}.log").open("xb") as log:
            child = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        if not child.returncode:
            with (output / f"{name}.json").open("xb") as dest:
                dest.write(capture.read_bytes())
        return child.returncode, monotonic() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--frontend", type=Path, default=ROOT / ".local/verify/src/frontend")
    parser.add_argument("--browsers", type=Path, default=ROOT / ".local/verify/browser")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--suite", action="append", choices=SUITES)
    matrix_option(parser)
    args = parser.parse_args()
    names = args.suite or SUITES
    if sys.platform != "linux" or not os.geteuid() or not __debug__:
        parser.error("use unprivileged Linux with Python assertions enabled")
    if len(set(names)) != len(names) or not 1 <= args.jobs <= 16:
        parser.error("choose unique suites and 1 to 16 workers")
    os.umask(0o077)
    scratch = os.environ.get("RUST_TMPDIR") or os.environ.get("TMPDIR") or "/builder/RAN"
    parent = Path(scratch).resolve(strict=True)
    if parent.is_relative_to("/tmp") or not os.access(parent, os.W_OK | os.X_OK):
        parser.error("set RUST_TMPDIR to a writable scratch directory outside /tmp")
    tempfile.tempdir = str(parent)
    binary = args.binary.resolve(strict=True)
    frontend = args.frontend.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    if not (frontend / "dist/index.html").is_file() or not (frontend / "node_modules").is_dir():
        parser.error("provide a built copy of the original frontend")
    if args.matrix_source:
        matrix_package(binary, frontend / "dist", args.matrix_source)
    with binary.open("rb") as source:
        print("Candidate", file_digest(source, "sha256").hexdigest(), flush=True)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    failures = []
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        futures = {
            executor.submit(run, name, binary, frontend, browsers, args.output, args.matrix_source): name
            for name in names
        }
        for index, future in enumerate(as_completed(futures), 1):
            name = futures[future]
            try:
                code, elapsed = future.result()
            except OSError as error:
                print("Execution error", name, error.strerror, flush=True)
                code, elapsed = 1, 0
            if code:
                failures.append(name)
            print(f"{index}/{len(names)} {name} exit={code} seconds={elapsed:.1f}", flush=True)
    if args.matrix_source:
        matrix_package(binary, frontend / "dist", args.matrix_source)
    if failures:
        raise SystemExit("Failed suites: " + " ".join(sorted(failures)))


if __name__ == "__main__":
    main()
