#!/usr/bin/env python3
"""Owner-only installation of a managed update timer. Never restart RC."""

import argparse
import json
import os
import re
import runpy
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent


def put(path, content, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
        os.fchmod(f.fileno(), mode)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--public-key", default=HERE / "github-release.pub", type=Path)
    cli.add_argument("--channel", choices=("stable", "preview"), default="stable")
    cli.add_argument("--local-publisher")
    cli.add_argument("--admin", action="append", default=[])
    args = cli.parse_args()
    os.umask(0o077)
    root = args.root.resolve(strict=True)
    if not os.geteuid() or not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(root)):
        cli.error("Requires the deployment owner and a canonical installation path")
    state = root / "state/central"
    updates = state / "updates"
    for path in (root, root / "config", root / "bin", root / "state", state):
        if (
            not path.is_dir()
            or path.is_symlink()
            or path.stat().st_uid != os.geteuid()
            or path.stat().st_mode & 0o077
        ):
            cli.error("Unsafe managed deployment")
    release = runpy.run_path(str(HERE / "binary-release.py"))
    try:
        key = release["read_public_key"](args.public_key)
    except ValueError as exc:
        cli.error(str(exc))
    der = subprocess.run(
        ["/usr/bin/openssl", "pkey", "-pubin", "-outform", "DER"], input=key, check=True, capture_output=True
    ).stdout
    if len(der) != 44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
        cli.error("Expected an Ed25519 public key")
    publisher = runpy.run_path(str(HERE / "publish-central.py"))
    policy = dict(channel=args.channel, policyVersion=2)
    if args.local_publisher:
        binding = publisher["artifact_binding"](root, args.local_publisher)
        if not binding:
            cli.error("Missing local publisher binding")
        release["read_public_key"](binding[1])
        policy["localPublisher"] = args.local_publisher
    info = publisher["package_info"](root / "codex-rc")
    if not info.get("version"):
        cli.error("Install a version-aware managed binary before enabling GitHub updates")
    release["version"](info["version"])
    with closing(sqlite3.connect((state / "central.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        admins = []
        if not args.admin:
            admins = [
                row[0] for row in db.execute("SELECT id FROM users WHERE enabled=1 AND platform_role='admin'")
            ]
            if len(admins) != 1 or (updates / "policy.json").exists():
                cli.error("Specify --admin for multiple administrators or reconfiguration")
        for name in args.admin:
            row = db.execute(
                "SELECT id FROM users WHERE username=? AND enabled=1 AND platform_role='admin'", (name,)
            ).fetchone()
            if not row:
                cli.error("Requires an enabled Web administrator")
            admins.append(row[0])
    updates.mkdir(mode=0o700, exist_ok=True)
    if updates.is_symlink() or updates.stat().st_uid != os.geteuid() or updates.stat().st_mode & 0o077:
        cli.error("Unsafe updates directory")
    support = HERE if (HERE / "update_state.py").is_file() else HERE.parent / "backend/codex_rc/central"
    shared = runpy.run_path(str(support / "update_state.py"))
    with shared["locked"](updates), publisher["release_lock"](root):
        publisher["assert_no_transaction"](root)
        if shared["read"](updates, "job.json").get("state") in shared["ACTIVE"]:
            cli.error("Update operation in progress")
        units = Path.home() / ".config/systemd/user"
        units.mkdir(parents=True, exist_ok=True)
        for file in ("web_identity.py", "update_state.py"):
            put(root / "bin" / file, (support / file).read_bytes())
        for file in ("binary-release.py", "publish-central.py", "github-update.py"):
            put(root / "bin" / file, (HERE / file).read_bytes(), 0o700)
        # Re-enrollment never reactivates an earlier unattended authorization.
        shared["write"](updates, "managed-settings.json", {})
        shared["write"](updates, "cache.json", {})
        put(root / "config/github-public.pem", key)
        put(
            updates / "policy.json",
            json.dumps(dict(policy, admins=admins)).encode(),
        )
        put(
            units / "codex-rc-update.service",
            f"""[Unit]
Description=Codex RC signed release check and authorized installation

[Service]
Type=oneshot
UMask=0077
NoNewPrivileges=yes
WorkingDirectory={root}
ExecStart=/usr/bin/python3 -I {root}/bin/github-update.py --root {root}
TimeoutStartSec=15min
TimeoutStopSec=5min
""".encode(),
        )
        put(
            units / "codex-rc-update.timer",
            b"""[Unit]
Description=Check the private Codex RC update queue

[Timer]
OnStartupSec=10s
OnUnitInactiveSec=15s
AccuracySec=2s

[Install]
WantedBy=timers.target
""",
        )
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", "codex-rc-update.timer"], check=True)


if __name__ == "__main__":
    main()
