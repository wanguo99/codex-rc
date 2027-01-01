"""A known reading revision survives a new SSH epoch only on a matching server revision."""

import argparse
import asyncio
from pathlib import Path
import tempfile

from reading_epoch_pair import EpochTarget
from runtime_pair import probe
from runtime_pair_targets import server
from rust_fixture import login


class RevisionTarget(EpochTarget):
    sequence = ("equal", "peer", "interrupted")

    def verify(self):
        self.verify_reads()
        assert len(self.epochs) == 4 and len(self.auth) == 4
        assert all(c == "/usr/bin/id -u" for c in self.commands)


async def run(home, binary, narrow):
    async with RevisionTarget(home / "alpha", narrow).listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                await host.enroll(client)
                await probe(
                    "rust" if binary else "python",
                    port,
                    root / "tls.crt",
                    password,
                    "reading_revision_pair.mjs",
                    narrow=narrow,
                )
                host.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe5-rev-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
