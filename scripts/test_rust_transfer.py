"""F24-112. Exercise both offline commands against the supplied Rust candidate."""

import argparse
from base64 import b64decode, b64encode
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import platform
import sqlite3
from time import time
from unittest.mock import patch

from codex_rc.server.repository import StateRepository
import rust_transfer as transfer
from rust_transfer_rehearsal.fixture import HASH, ledger
from rust_transfer_rehearsal.native import (
    COMPANION,
    DB,
    FILES,
    KEY,
    PERSONAL,
    Native,
    Rejected,
    fingerprint,
    host,
    local_path,
    require,
    sandbox,
    validate_path,
    writer,
)


def invoke(binary, action, packet, *options, ok=True, commit=None):
    if commit is not None:
        options = (*options, "--commit", commit)
    scratch = Path(os.environ["TMPDIR"])
    before = set(scratch.iterdir())
    output, errors = StringIO(), StringIO()
    with redirect_stdout(output), redirect_stderr(errors):
        result = transfer.main([action, str(packet), "--binary", str(binary), *options])
    require(before == set(scratch.iterdir()), "temporary transfer data survived")
    text = output.getvalue() + errors.getvalue()
    for private in ("recoveryKey", "session-key", "transfer-owner", str(packet), str(binary), str(scratch)):
        require(private not in text, "private material in transfer diagnostics")
    if not ok:
        require(result == 1 and not output.getvalue() and errors.getvalue(), "negative control admitted")
        return
    require(result == 0 and not errors.getvalue(), "transfer failed")
    return json.loads(output.getvalue())


def rejected_packets(binary, root, data, commit):
    path = root / "rejected.json"

    def reject(raw):
        path.write_bytes(raw)
        path.chmod(0o600)
        invoke(
            binary,
            "destination",
            path,
            "--sha256",
            transfer.digest(raw),
            "--allow-same-host",
            ok=False,
            commit=commit,
        )
        require(path.read_bytes() == raw, "rejected packet modified")

    def damaged(field, mutate):
        value = json.loads(data)
        mutate(value[field])
        reject(json.dumps(value).encode())

    reject(b'{"fixture":"duplicate",' + data[1:])
    for field, invalid in (("fixture", "codex-rc-maintenance-v1"), ("origin", "unknown")):
        value = json.loads(data)
        value[field] = invalid
        reject(json.dumps(value).encode())
    for field in ("final", "binary", "recoveryKey", "snapshotTimesNs"):
        value = json.loads(data)
        del value[field]
        reject(json.dumps(value).encode())
    damaged("binary", lambda entry: entry.update(sha256="incomplete"))
    damaged("binary", lambda entry: entry.update(arch="../candidate"))
    damaged("binary", lambda entry: entry.update(commit="invalid"))
    for bad in ("0", "0000000000000000001", 42, True, "9" * 19, "1.25", "../now"):
        damaged("snapshotTimesNs", lambda receipts, bad=bad: receipts.update(final=bad))
    damaged("snapshotTimesNs", lambda t: t.update(initial="1000000000000000000"))
    damaged("snapshotTimesNs", lambda t: t.update(final="8000000000000000000"))
    damaged("snapshotTimesNs", lambda receipts: receipts.update(final=receipts["initial"]))
    damaged("snapshotTimesNs", lambda t: t.update(initial=t["final"], final=t["initial"]))
    damaged("initial", lambda entry: entry.pop(PERSONAL))
    damaged("final", lambda entry: entry.pop(COMPANION))
    damaged("final", lambda entry: entry.update({DB: "%%%%"}))
    damaged("final", lambda entry: entry.update({"manifest.json": "AAAA" * 1367}))
    for name in ("../outside", r"..\outside", r"C:\outside", r"\\host\share", DB + ":data", DB.upper()):
        damaged("final", lambda entry, name=name: entry.update({name: "Zg=="}))
    require(not (root / "outside").exists(), "accepted a packet-controlled pathname")
    for name, field, bad in (
        ("manifest.json", "schema", 24),
        ("manifest.json", "format", True),
        ("manifest.json", "schema", 25.0),
        (COMPANION, "personalSchema", True),
        (COMPANION, "tag", "0" * 64),
        (COMPANION, "extra", "outside"),
    ):
        value = json.loads(data)
        image = value["final"]
        record = json.loads(b64decode(image[name]))
        record[field] = bad
        image[name] = b64encode(json.dumps(record, separators=(",", ":"), sort_keys=True).encode()).decode()
        reject(json.dumps(value).encode())
    value = json.loads(data)
    nested = b'{"format":1,' + b64decode(value["initial"]["manifest.json"])[1:]
    value["initial"]["manifest.json"] = b64encode(nested).decode()
    reject(json.dumps(value).encode())
    value = json.loads(data)
    value["initial"], value["final"] = value["final"], value["initial"]
    reject(json.dumps(value).encode())
    value = json.loads(data)
    value["final"] = value["initial"]
    reject(json.dumps(value).encode())
    value = json.loads(data)
    value["recoveryKey"] = b64encode(os.urandom(32)).decode()
    reject(json.dumps(value).encode())

    # Recompute both the ordinary file checksum and the out-of-band digest.
    # The Rust record must still authenticate the exact personal database.
    value = json.loads(data)
    image = value["initial"]
    personal = b64decode(image[PERSONAL])
    personal = personal[:-1] + bytes([personal[-1] ^ 1])
    image[PERSONAL] = b64encode(personal).decode()
    companion = json.loads(b64decode(image[COMPANION]))
    companion["personalSha256"] = transfer.digest(personal)
    image[COMPANION] = b64encode(
        json.dumps(companion, separators=(",", ":"), sort_keys=True).encode()
    ).decode()
    reject(json.dumps(value).encode())


def exercise(binary, root, commit=None):
    packet = root / "synthetic.json"
    decoy = root / "existing-state"
    host.ensure_private_directory(decoy)
    (decoy / DB).write_bytes(b"unused")
    with patch.dict(os.environ, CODEX_RC_CENTRAL_DIR=str(decoy), CODEX_RC_CONFIG=str(decoy / "absent")):
        sent = invoke(binary, "source", packet, commit=commit)
        data = packet.read_bytes()
        digest = transfer.digest(data)
        require(sent["source"] == platform.system() and sent["sha256"] == digest, "wrong source evidence")
        require(sent["sourceBinary"]["sha256"] == fingerprint(binary), "wrong source candidate")
        require(sent["sourceBinary"].get("commit") == commit, "wrong source commit")
        host.private_file(packet)
        require(packet.stat().st_nlink == 1, "linked output")
        value = json.loads(data)
        require(value["recoveryKey"] not in json.dumps(sent), "recovery key in source report")
        require(
            sent["snapshotTimesNs"] == value["snapshotTimesNs"]
            and int(sent["snapshotTimesNs"]["initial"]) < int(sent["snapshotTimesNs"]["final"]),
            "missing native publication times",
        )
        for name in ("initial", "final"):
            require(set(value[name]) == set(FILES), "unexpected material exported")
        require(
            sent["verifiedSnapshot"] == transfer.digest(b64decode(value["final"][DB])),
            "wrong final snapshot digest",
        )
        invoke(binary, "source", packet, ok=False, commit=commit)
        invoke(binary, "destination", packet, "--sha256", digest, ok=False, commit=commit)
        invoke(
            binary, "destination", packet, "--sha256", "0" * 64, "--allow-same-host", ok=False, commit=commit
        )
        options = ["--sha256", digest, "--allow-same-host"]
        wrong = "1" * 40 if commit != "1" * 40 else "2" * 40
        invoke(binary, "destination", packet, *options, commit=wrong, ok=False)
        if commit:
            invoke(binary, "destination", packet, *options, ok=False)
            invoke(binary, "source", root / "wrong-build", commit=wrong, ok=False)
            require(not (root / "wrong-build").exists(), "unverified build published")
        if os.name == "posix":
            packet.chmod(0o644)
            invoke(binary, "destination", packet, *options, ok=False, commit=commit)
            packet.chmod(0o600)
            link = root / "link.json"
            link.symlink_to(packet)
            invoke(binary, "destination", link, *options, ok=False, commit=commit)
            linked = root / "linked-parent"
            linked.symlink_to(root, target_is_directory=True)
            invoke(binary, "destination", linked / packet.name, *options, ok=False, commit=commit)
            candidate_link = root / "candidate-link"
            candidate_link.symlink_to(binary)
            invoke(candidate_link, "destination", packet, *options, ok=False, commit=commit)
            hard = root / "hard.json"
            hard.hardlink_to(packet)
            invoke(binary, "destination", packet, *options, ok=False, commit=commit)
            hard.unlink()
        rejected_packets(binary, root, data, commit)
        # Copying to a different filesystem can replace the envelope mtime.
        # The authenticated history and the independently supplied digest govern receipt.
        os.utime(packet, (1_000_000_000, 1_000_000_000))
        stamp = packet.stat().st_mtime_ns
        received = invoke(binary, "destination", packet, *options, commit=commit)
        require(value["recoveryKey"] not in json.dumps(received), "recovery key in receipt")
    require(
        (decoy / DB).read_bytes() == b"unused" and list(decoy.iterdir()) == [decoy / DB], "ambient state used"
    )
    require(packet.read_bytes() == data and packet.stat().st_mtime_ns == stamp, "original packet changed")
    require(
        received["sameHost"] is True
        and received["source"] == received["destination"] == platform.system()
        and received["sourceBinary"] == received["destinationBinary"] == sent["sourceBinary"]
        and received["verifiedSnapshot"] == sent["verifiedSnapshot"]
        and received["snapshotTimesNs"] == sent["snapshotTimesNs"]
        and received["schema"] == sent["schema"] == 25
        and received["personalSchema"] > 0
        and received["sha256"] == digest,
        "receipt evidence mismatch",
    )
    require(
        {
            "old-device-revoked",
            "snapshot-times-verified",
            "fresh-device-revoked",
            "revocation-times-preserved",
            "target-revoked",
            "source-required",
            "active-writer-excluded",
            "native-operation-not-replayed",
            "fallback-reconciled",
            "loopback-rechecked",
            "rotated-credentials-readable",
            "operation-conflict-blocked",
        }
        <= set(received["checks"]),
        "missing handover checks",
    )


def path_rules():
    # These are lexical tests on all hosts. They perform no drive or share lookup.
    validate_path(PureWindowsPath(r"C:\Rust RC\私有\snapshot.json"))
    validate_path(PurePosixPath("/private/var/folders/fixture/snapshot.json"))
    validate_path(PurePosixPath("/Users/fixture/Rust RC/snapshot.json"))
    for path in [
        PureWindowsPath(r"C:relative"),
        PureWindowsPath(r"\rooted"),
        PureWindowsPath(r"\\server\share\input"),
        PureWindowsPath(r"\\?\C:\state\input"),
        PureWindowsPath(r"\\.\NUL"),
        *(
            PureWindowsPath("C:/state") / name
            for name in (
                "../outside",
                "AUX.json",
                "LPT1",
                "com².log",
                "file:stream",
                "bad.",
                "name ",
                "file*",
            )
        ),
        PurePosixPath("//share/input"),
        PurePosixPath("/private/tmp/fixture"),
        PurePosixPath("/private/var/../tmp/fixture"),
    ]:
        try:
            validate_path(path)
        except Rejected:
            continue
        raise AssertionError("unsafe platform path accepted")


def legacy_devices(binary, root, commit):
    """Stage a genuine v7 personal image with one old and one active device."""
    cli = Native(binary, root, commit)
    state, staged = root / "source", root / "staged"
    cli.initialize(state)
    repo = StateRepository(state / DB)
    user = repo.create_user("legacy-browser", HASH)["id"]
    old = repo.issue(user, HASH, "revoked-before-backup", time() + 3600)
    current = repo.issue(user, HASH, "active-at-backup", time() + 3600)
    repo.revoke(user, old)
    require(not repo.active_device(user, old) and repo.active_device(user, current), "invalid fixture")
    # Use distinct fractional times so integer truncation, unconditional replace
    # and failure to copy the newer source value all produce different results.
    past = int(time()) - 600
    with repo.db(write=True) as db:
        db.execute("UPDATE revocations SET revoked=? WHERE kind='device' AND object_id=?", (past + 0.25, old))
        revoked = db.execute("SELECT revoked_at FROM devices WHERE id=?", (old,)).fetchone()[0]
    with closing(sqlite3.connect(state / PERSONAL)) as db, db:
        db.executescript(
            """DROP TABLE chat_controls;
               PRAGMA user_version=7;
               INSERT INTO reading VALUES ('legacy','fixture','thread',0,27,'marker');"""
        )
    original = fingerprint(state / PERSONAL)
    archive = cli.backup(state)
    sealed = transfer.snapshot(archive)
    require(cli.verify(archive, state / KEY) == 7, "legacy personal version lost")
    cli.restore(archive, state / KEY, staged)
    require(
        fingerprint(state / PERSONAL) == original and transfer.snapshot(archive) == sealed,
        "legacy source or backup migrated in place",
    )
    with closing(sqlite3.connect((staged / PERSONAL).as_uri() + "?mode=ro", uri=True)) as db:
        require(
            db.execute("PRAGMA user_version").fetchone()[0] == 8
            and db.execute("SELECT COUNT(*) FROM chat_controls").fetchone() == (0,)
            and db.execute("SELECT * FROM reading").fetchall()
            == [("legacy", "fixture", "thread", 0, 27, "marker")],
            "personal upgrade lost data",
        )
    with StateRepository.inspect(staged / DB) as db:
        devices = dict(db.execute("SELECT id,revoked_at FROM devices"))
        require(
            len(devices) == 2
            and devices[old] == revoked
            and devices[current] is not None
            and not db.execute("SELECT 1 FROM web_sessions").fetchone(),
            "restore changed an old revocation or admitted an active device",
        )
    isolated = ledger(staged)
    require(isolated[("device", old)] == past + 0.25, "historical ledger rewritten")
    repo.revoke(user, current)
    with repo.db(write=True) as db:
        db.executemany(
            "UPDATE revocations SET revoked=? WHERE kind='device' AND object_id=?",
            [(past + 1.75, old), (past + 2.5, current)],
        )
    authority = ledger(state)
    expected = {("device", old): past + 1.75, ("device", current): isolated[("device", current)]}
    require(
        authority[("device", old)] > isolated[("device", old)]
        and authority[("device", current)] < isolated[("device", current)],
        "invalid timestamp fixture",
    )
    unchanged = dict(disabledUsers=0, departedUsers=0, disabledTargets=0, revokedBindings=0, removedGrants=0)
    require(
        cli.reconcile(state, staged) == dict(authorization="isolated", changes=unchanged, conflicts=[])
        and ledger(staged) == isolated,
        "device preview changed staged authority",
    )
    require(
        cli.reconcile(state, staged, apply=True)
        == dict(authorization="released", changes=unchanged, conflicts=[])
        and ledger(staged) == expected
        and ledger(state) == authority,
        "did not merge the newest revocation per device",
    )
    cli.inspect(staged, "released")
    with writer(staged):
        released = StateRepository(staged / DB)
        require(
            not released.active_device(user, old)
            and not released.active_device(user, current)
            and released.identity("revoked-before-backup") is None
            and released.identity("active-at-backup") is None,
            "released a legacy browser",
        )
    cli.unchanged()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path)
    parser.add_argument("--commit", help="require this full source commit in the native package manifest")
    args = parser.parse_args()
    candidate = local_path(args.binary)
    path_rules()
    with sandbox() as temporary:
        legacy_devices(candidate, temporary, args.commit)
    with sandbox() as temporary:
        exercise(candidate, temporary, args.commit)
    print("F24-112 isolated Rust transfer passed (explicit same-OS rehearsal)")
