"""Private, aggregate operational observations. No browser credentials or native writes."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from .central.config import private_file, validate_private_dir

INTERVAL = 15
STALE_SECONDS = 45
EVENT_STALL_SECONDS = 10
LOG = logging.getLogger(__name__)


class EventHealth:
    """Track server progress, not time since the last (possibly absent) native event."""

    def __init__(self):
        self.streams = {}
        self.send_failures = 0

    def opened(self):
        stream = object()
        self.progress(stream)
        return stream

    def progress(self, stream):
        self.streams[stream] = time.monotonic()

    def closed(self, stream):
        self.streams.pop(stream, None)

    def summary(self):
        now = time.monotonic()
        return {
            "eventStreams": len(self.streams),
            "stalledStreams": sum(now - tick > EVENT_STALL_SECONDS for tick in self.streams.values()),
            "eventSendFailures": self.send_failures,
        }


def snapshot_path(database, mode):
    return database.parent / f"operational-{mode}.json"


def publish_snapshot(path, counts):
    validate_private_dir(path.parent)
    # Replace never follows the destination symlink. The staging file is private.
    fd, name = tempfile.mkstemp(prefix=".operational-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump({"version": 1, "pid": os.getpid(), "observedAt": time.time(), **counts}, stream)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


async def observe_runtime(database, mode, collect):
    path = snapshot_path(database, mode)
    while True:
        try:
            await asyncio.to_thread(publish_snapshot, path, collect())
        except (ValueError, OSError):
            LOG.warning("Private operational observation unavailable.")
        await asyncio.sleep(INTERVAL)


def unknown_operations(database, mode):
    private_file(database)
    with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        db.execute("PRAGMA query_only=ON")
        if mode == "central":
            count, oldest = db.execute(
                "SELECT COUNT(*), MIN(updated_at) FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL"
            ).fetchone()
            # Older compatible databases may not yet have the legacy ledger.
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='local_legacy_operations'").fetchone():
                extra, stamp = db.execute(
                    "SELECT COUNT(*), MIN(updated) FROM local_legacy_operations WHERE unresolved=1 AND reviewed_at IS NULL"
                ).fetchone()
                count += extra
                oldest = min((v for v in (oldest, stamp) if v is not None), default=None)
        else:
            count, oldest = db.execute(
                "SELECT COUNT(*), MIN(updated) FROM operations WHERE state='unknown'"
            ).fetchone()
    return {"count": count, "oldestAgeSeconds": max(0, int(time.time() - oldest)) if oldest else None}


def failed_targets(database):
    """Count last failed real connections; ignore revoked and intentionally disconnected targets."""
    private_file(database)
    with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        db.execute("PRAGMA query_only=ON")
        return db.execute(
            """SELECT COUNT(*) FROM targets t
               WHERE t.status!='disabled'
                 AND (SELECT a.error_code FROM connection_attempts a
                      WHERE a.target_id=t.id ORDER BY a.created_at DESC, a.operation_id DESC LIMIT 1)
                     NOT IN ('manual_disconnect','authorization_changed')"""
        ).fetchone()[0]


def certificate_seconds(path):
    from cryptography import x509

    with path.open("rb") as stream:
        certificate = x509.load_pem_x509_certificate(stream.read(1024 * 1024))
    now = time.time()
    return int(
        certificate.not_valid_after_utc.timestamp() - now
    ), certificate.not_valid_before_utc.timestamp() <= now


def backup_age(directory, mode):
    """Freshness of published artifacts, NOT proof of recoverability."""
    if not directory.exists():
        return None
    validate_private_dir(directory)
    newest = None
    patterns = {
        "central": r"central-(\d{16,20})",
        "local": r"state-(\d{16,20})\.sqlite3",
        "combined": r"combined-(\d{16,20})\.rcb",
    }
    for item in directory.iterdir():
        match = re.fullmatch(patterns[mode], item.name)
        if not match:
            continue
        try:
            if mode == "central":
                validate_private_dir(item)
                for filename in ("manifest.json", "central.sqlite3", "key-envelope"):
                    private_file(item / filename)
            else:
                private_file(item)
            stamp = int(match[1]) / 1e9
            if stamp <= time.time() + 60:
                newest = max(newest or 0, stamp)
        except (ValueError, OSError):
            continue
    return max(0, int(time.time() - newest)) if newest else None


def lock_owner(directory):
    """Observe Linux flock state without acquiring a competing startup lock."""
    st = directory.stat()
    expected = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    for line in Path("/proc/locks").read_text().splitlines():
        parts = line.split()
        if len(parts) < 8 or parts[1:4] != ["FLOCK", "ADVISORY", "WRITE"]:
            continue
        major, minor, inode = parts[5].split(":")
        if (int(major, 16), int(minor, 16), int(inode)) == expected:
            return int(parts[4])
    return None


def runtime_status(database, mode, owner):
    path = snapshot_path(database, mode)
    private_file(path)
    if path.stat().st_size > 4096:
        raise ValueError("Invalid observation.")
    raw = json.loads(path.read_text())
    age = time.time() - raw["observedAt"]
    if raw["version"] != 1 or not 0 <= age <= STALE_SECONDS or owner is None or raw["pid"] != owner:
        raise ValueError("Stale observation.")
    # Fixed allowlist: never echo unknown keys or paths.
    fields = (
        "eventStreams",
        "stalledStreams",
        "eventSendFailures",
        "onlineTargets",
        "connectingTargets",
        "degradedTargets",
        "stalledFeeds",
        "inFlightReads",
    )
    result = {name: raw[name] for name in fields if name in raw}
    if any(type(value) is not int or value < 0 for value in result.values()):
        raise ValueError("Invalid observation counts.")
    if not set(fields[:6]) <= result.keys():
        raise ValueError("Incomplete observation.")
    return {"ageSeconds": int(age), **result}


def report(config, mode, *, backup_dir=None, backup_hours=24, cert_days=30, combined=False):
    from .cli import probe

    database = config.database if mode == "central" else config.session_db
    alerts = []
    data = {"mode": mode, "alerts": alerts}

    def check(name, fn):
        try:
            value = fn()
        except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
            alerts.append(name + "_unavailable")
            return None
        return value

    data["live"] = probe("live", mode, config)
    data["ready"] = probe("ready", mode, config)
    if not data["live"]:
        alerts.append("service_unreachable")
    elif not data["ready"]:
        alerts.append("service_not_ready")
    owner = check("instance_lock", lambda: lock_owner(database.parent))
    data["instanceLock"] = "held" if owner else "not_observed"
    if bool(owner) != data["live"]:
        alerts.append("instance_lock_mismatch")
    if mode == "central" and config.local_target and config.local_target.legacy_db:
        legacy_owner = check("legacy_lock", lambda: lock_owner(config.local_target.legacy_db.parent))
        if owner != legacy_owner or not legacy_owner:
            alerts.append("legacy_lock_mismatch")
    data["runtime"] = check("runtime_observation", lambda: runtime_status(database, mode, owner))
    if runtime := data["runtime"]:
        if runtime["degradedTargets"]:
            alerts.append("target_degraded")
        if runtime.get("stalledFeeds") or runtime["stalledStreams"]:
            alerts.append("event_delivery_stalled")
    if mode == "central":
        data["failedTargets"] = check("target_failures", lambda: failed_targets(database))
        if data["failedTargets"]:
            alerts.append("target_connection_failed")
    data["unknownOperations"] = check("operations", lambda: unknown_operations(database, mode))
    if data["unknownOperations"] and data["unknownOperations"]["count"]:
        alerts.append("unknown_operations_pending")
    cert = check("certificate", lambda: certificate_seconds(config.tls_cert))
    data["certificateRemainingSeconds"] = cert[0] if cert else None
    if cert and (not cert[1] or cert[0] < cert_days * 86400):
        alerts.append("certificate_expiring_or_invalid")
    kind = "combined" if combined else mode
    directory = backup_dir or database.parent / ("combined-backups" if combined else "backups")
    data["backupAgeSeconds"] = check("backup", lambda: backup_age(directory, kind))
    if data["backupAgeSeconds"] is None or data["backupAgeSeconds"] > backup_hours * 3600:
        alerts.append("backup_missing_or_stale")
    return data


def monitor_cli(argv):
    from .cli import mode_config, combined_configs
    from .config_file import configuration_environment

    parser = argparse.ArgumentParser(description="Read-only private deployment health report (JSON).")
    parser.add_argument("-c", "--config", type=Path)
    parser.add_argument("--mode", choices=("local", "central", "combined"))
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--backup-hours", type=int, default=24)
    parser.add_argument("--certificate-days", type=int, default=30)
    args = parser.parse_args(argv)
    if not 1 <= args.backup_hours <= 87600 or not 1 <= args.certificate_days <= 3650:
        parser.error("Thresholds must be positive and bounded.")
    try:
        settings = dict(
            backup_dir=args.backup_dir, backup_hours=args.backup_hours, cert_days=args.certificate_days
        )
        if args.mode == "combined":
            if args.config:
                from .combined import CombinedProfile, load_profiles

                profile = CombinedProfile.read(args.config)
                local, central = load_profiles(profile.local, profile.central)
            else:
                local, central = combined_configs()
            settings["backup_dir"] = args.backup_dir or central.database.parent / "combined-backups"
            reports = [
                report(cfg, mode, combined=True, **settings)
                for cfg, mode in ((local, "local"), (central, "central"))
            ]
        else:
            with configuration_environment(args.config, args.mode) as mode:
                reports = [report(mode_config(mode), mode, **settings)]
    except (OSError, ValueError, sqlite3.Error):
        print(json.dumps({"alerts": ["configuration_unavailable"]}))
        return 1
    print(json.dumps({"reports": reports}, indent=2))
    return int(any(row["alerts"] for row in reports))
