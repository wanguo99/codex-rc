"""F05-014/015. Stock approval visibility with the same offline binding in both modes."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import login
from test_rust_accounts import rotate
from test_rust_target_browser import browser
from test_rust_target_policy import approval, connect, public_key


async def run(root, binary, dist, claim):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def service(direct):
        if not binary:
            return start_python(root, port, dist, ssh_direct_only=direct)
        profile = root / "test.toml"
        profile.write_text(f"port={port}\nconfig_dir='state'\nssh_direct_only={str(direct).lower()}\n")
        profile.chmod(0o600)
        return start_rust(root, port, binary)

    password = secrets.token_urlsafe(24)
    _, fingerprint = public_key(root)
    with service(False) as (initial, cert, path):
        async with login(url, cert.parent, initial) as actor:
            await rotate(actor, initial, password)
    identifier = approval(path, binary, free_port(), "/fixture/approval.sock")
    for direct in (False,) if claim else (True, False):
        with service(direct) as (_, _, path):
            await browser(
                dist,
                url=url,
                password=password,
                fingerprint=fingerprint,
                approval={"id": identifier, "direct": direct, "claim": claim},
            )
            with connect(path) as db:
                rows = db.execute("SELECT target_id FROM approved_bindings").fetchall()
                check(len(rows) == 1 and bool(rows[0][0]) == bool(claim), "explicit claim only")
                if claim:
                    check(
                        db.execute("SELECT target_id,role FROM target_grants").fetchall()
                        == [(rows[0][0], "owner")],
                        "one offline owner",
                    )
                    check(
                        not db.execute("SELECT 1 FROM environment_requests").fetchall(), "no pending request"
                    )
                check(not db.execute("SELECT 1 FROM connection_attempts").fetchall(), "no admission")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium claim via " + claim
        if claim
        else "Chromium direct mode hides and approval mode offers the same unclaimed fingerprint",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--claim", action="store_true")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for claim in ("button", "request") if args.claim else (None,):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), claim))
    finish()
