"""Rehearse a synthetic handover with two explicitly selected Rust executables.

With PYTHONPATH=backend and a private TMPDIR, run
  python -B scripts/rust_transfer.py source PACKET --binary SOURCE
  python -B scripts/rust_transfer.py destination PACKET --binary TARGET --sha256 DIGEST

Keep PACKET private. It contains the disposable recovery key and both native
snapshots. Supply the source report's digest independently at the destination.
The same OS requires --allow-same-host. No service is started and no directory
from the packet is opened. Only the source packet survives the rehearsal.
Use --commit FULL_SHA on both ends for build-pinned evidence. This requires
matching native and Web commits in both executables' embedded package reports.
An unpinned run records the version and executable digest only.
"""

import argparse
from base64 import b64decode, b64encode
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys

from codex_rc.platform import host, write_new_private_file
from rust_transfer_rehearsal import fixture, handover
from rust_transfer_rehearsal.native import (
    BUILD_PROFILES,
    COMPANION,
    DB,
    FILES,
    KEY,
    PERSONAL,
    RUST_ARCH,
    RUST_OS,
    SCHEMA,
    Native,
    Rejected,
    fingerprint,
    local_path,
    parse,
    private,
    read,
    require,
    sandbox,
    stamp,
)

FORMAT = "codex-rc-rust-transfer-v1"
MAX_PACKET = 32 << 20


def digest(value):
    return hashlib.sha256(value).hexdigest()


def limit(name):
    return (8 << 20) if name in (DB, PERSONAL) else 4096


def encode(path, maximum):
    return b64encode(read(path, maximum)).decode("ascii")


def decode(value, maximum):
    require(isinstance(value, str) and 0 < len(value) <= 4 * ((maximum + 2) // 3), "invalid packet field")
    result = b64decode(value, validate=True)
    require(0 < len(result) <= maximum and b64encode(result).decode() == value, "invalid encoding")
    return result


def snapshot(directory):
    private(directory)
    require({path.name for path in directory.iterdir()} == set(FILES), "unexpected snapshot contents")
    return {name: encode(directory / name, limit(name)) for name in FILES}


def check_times(times):
    # Keep nanoseconds as decimal strings across JSON implementations. Only
    # compare the two source readings, never the receiving filesystem clock.
    require(
        type(times) is dict
        and set(times) == {"initial", "final"}
        and all(isinstance(t, str) and re.fullmatch("[1-9][0-9]{18}", t) for t in times.values())
        and int(times["initial"]) < int(times["final"]) < 2**63,
        "invalid snapshot chronology",
    )
    return times


def check_binary(binary, commit):
    fields = {"arch", "sha256", "version"}
    if commit is not None:
        fields.update(("commit", "buildProfile"))
    require(
        type(binary) is dict
        and set(binary) == fields
        and all(isinstance(value, str) for value in binary.values())
        and re.fullmatch("[0-9a-f]{64}", binary["sha256"])
        and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", binary["version"])
        and binary["arch"].lower() in RUST_ARCH
        and (
            commit is None
            or (
                re.fullmatch("[0-9a-f]{40}", commit)
                and binary["commit"] == commit
                and binary["buildProfile"] in BUILD_PROFILES
            )
        ),
        "missing or inconsistent source executable evidence",
    )


def unpack(directory, data):
    require(type(data) is dict and data.keys() == set(FILES), "missing or unexpected native files")
    host.ensure_private_directory(directory)
    for name in FILES:
        write_new_private_file(directory / name, decode(data[name], limit(name)))
    manifest = read(directory / "manifest.json", 4096)
    files = {name: fingerprint(directory / name) for name in (DB, "key-envelope")}
    parsed = parse(manifest)
    require(
        parsed == dict(format=1, schema=SCHEMA, files=files)
        and type(parsed["format"]) is int
        and type(parsed["schema"]) is int,
        "snapshot manifest mismatch",
    )
    companion = parse(read(directory / COMPANION, 4096))
    hashes = {"manifestSha256", "personalSha256", "marker", "tag"}
    require(
        set(companion) == hashes | {"format", "personalSchema"}
        and type(companion["format"]) is int
        and companion["format"] == 1
        and type(companion["personalSchema"]) is int
        and companion["personalSchema"] > 0
        and all(isinstance(companion[k], str) and re.fullmatch("[0-9a-f]{64}", companion[k]) for k in hashes)
        and companion["manifestSha256"] == digest(manifest)
        and companion["personalSha256"] == fingerprint(directory / PERSONAL),
        "wrong Rust companion",
    )


def source(args, root):
    require(not os.path.lexists(args.packet), "packet already exists")
    cli = Native(args.binary, root, args.commit)
    check_binary(cli.info, args.commit)
    state = root / "source"
    initial, final = fixture.create(cli, state)
    package = dict(
        fixture=FORMAT,
        origin=platform.system(),
        binary=cli.info,
        snapshotTimesNs=check_times(
            {
                "initial": initial.name.removeprefix("central-"),
                "final": final.name.removeprefix("central-"),
            }
        ),
        recoveryKey=encode(state / KEY, 32),
        initial=snapshot(initial),
        final=snapshot(final),
    )
    fixture.check_chronology(initial, final, package["snapshotTimesNs"])
    data = json.dumps(package, sort_keys=True, separators=(",", ":")).encode("ascii")
    require(len(data) <= MAX_PACKET, "packet too large")
    report = dict(
        source=package["origin"],
        sourceBinary=cli.info,
        snapshotTimesNs=package["snapshotTimesNs"],
        sha256=digest(data),
        schema=SCHEMA,
        verifiedSnapshot=fingerprint(final / DB),
        checks=[
            "native-setup",
            "vault-rotation-resumed",
            "pending-backup-rejected",
            "concurrent-backup-rejected",
            "online-committed-snapshot",
            "snapshot-times-verified",
        ],
    )
    if os.name == "nt":
        report["checks"].append("file-in-use-rotation-retry")
    cli.unchanged()
    private(args.packet.parent)
    write_new_private_file(args.packet, data)
    require(read(args.packet, MAX_PACKET) == data, "packet publication failed")
    return report


def destination(args, root):
    require(re.fullmatch("[0-9a-f]{64}", args.sha256), "invalid source digest")
    received = stamp(args.packet.lstat())
    data = read(args.packet, MAX_PACKET)
    require(digest(data) == args.sha256, "source digest mismatch")
    package = parse(data)
    require(
        set(package) == {"fixture", "origin", "binary", "recoveryKey", "initial", "final", "snapshotTimesNs"}
        and package["fixture"] == FORMAT
        and package["origin"] in RUST_OS,
        "invalid synthetic transfer packet",
    )
    binary = package["binary"]
    check_binary(binary, args.commit)
    times = check_times(package["snapshotTimesNs"])
    same = package["origin"] == platform.system()
    require(not same or args.allow_same_host, "same OS requires --allow-same-host")
    key, initial, final = root / KEY, root / "initial", root / "final"
    recovery = decode(package["recoveryKey"], 32)
    require(len(recovery) == 32, "invalid synthetic recovery key")
    write_new_private_file(key, recovery)
    unpack(initial, package["initial"])
    unpack(final, package["final"])
    require(fingerprint(initial / DB) != fingerprint(final / DB), "missing final authority")
    cli = Native(args.binary, root, args.commit)
    check_binary(cli.info, args.commit)
    personal = handover.exercise(cli, root, initial, final, key, times)
    cli.unchanged()
    require(
        snapshot(initial) == package["initial"]
        and snapshot(final) == package["final"]
        and read(key, 32) == recovery,
        "native images changed during receipt",
    )
    require(
        read(args.packet, MAX_PACKET) == data and stamp(args.packet.lstat()) == received,
        "packet changed during receipt",
    )
    return dict(
        source=package["origin"],
        sourceBinary=binary,
        snapshotTimesNs=times,
        destination=platform.system(),
        destinationBinary=cli.info,
        sameHost=same,
        sha256=args.sha256,
        schema=SCHEMA,
        personalSchema=personal,
        verifiedSnapshot=fingerprint(final / DB),
        checks=[
            "native-snapshots-verified",
            "snapshot-times-verified",
            "personal-restored",
            "source-required",
            "active-writer-excluded",
            "operation-conflict-blocked",
            "offline-handover",
            "old-device-revoked",
            "fresh-device-revoked",
            "revocation-times-preserved",
            "target-revoked",
            "native-operation-not-replayed",
            "loopback-rechecked",
            "rotated-credentials-readable",
            "fallback-reconciled",
            "tampered-snapshot-rejected",
        ],
    )


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(required=True)
    for action in (source, destination):
        sub = actions.add_parser(action.__name__, allow_abbrev=False)
        sub.set_defaults(action=action)
        sub.add_argument("packet", type=Path, help="private synthetic JSON file")
        sub.add_argument("--binary", type=Path, required=True, help="trusted native Rust executable")
        sub.add_argument("--commit", help="require this full source commit in both embedded build manifests")
        if action is destination:
            sub.add_argument("--sha256", required=True, help="digest from the trusted source report")
            sub.add_argument("--allow-same-host", action="store_true", help="allow a same-OS rehearsal")
    args = parser.parse_args(argv)
    args.packet = local_path(args.packet)
    require(platform.system() in RUST_OS, "unsupported host platform")
    private(args.packet.parent)
    with sandbox() as root:
        return args.action(args, root)


def main(argv=None):
    try:
        report = run(argv)
    except Rejected as error:
        print(f"Transfer refused. {error}", file=sys.stderr)
        return 1
    except Exception:
        # SQLite diagnostics, process output, keys and local paths are private.
        print("Transfer refused. Invalid private input or failed rehearsal.", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
