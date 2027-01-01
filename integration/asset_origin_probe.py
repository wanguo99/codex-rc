"""Private 018 A/B authentication shell only, via the synthetic pairing HTTPS fixture."""

import asyncio
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory


if __name__ == "__main__":
    assert __debug__ and Path.cwd() == Path("/lab")
    assert sys.argv[1:] in (["A", "origin", "both"], ["B", "origin", "both"])
    assert {n for _, n in socket.if_nameindex()} == {"lo"}
    import runtime_pair

    original = runtime_pair.probe

    async def run(mode, port, *args, **kwargs):
        assert mode == "python" and port > 1024 and port not in (7002, 6202, 8001)
        return await original(mode, port, *args, **kwargs)

    runtime_pair.probe = run
    rows = Path("/r/asset.jsonl")
    assert not rows.exists()
    try:
        with TemporaryDirectory() as home:
            asyncio.run(runtime_pair.python_pair(Path(home), "asset_origin_pair.mjs"))
    finally:
        if rows.is_file():
            for line in rows.read_text().splitlines():
                print("OBS", line, flush=True)
