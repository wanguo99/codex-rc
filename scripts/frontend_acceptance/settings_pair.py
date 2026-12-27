"""Exercise settings against the same isolated Python and Rust static build.

Use the runtime_pair.py invocation, substituting settings_pair.py. The server
notification transport never leaves this process. Only success and refusal
counts are retained, without login, device, notification or session data.
"""

import argparse
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch

from codex_rc.server import update_state
from runtime_pair import python_pair, rust_pair


def prepare(home, admin):
    directory = home / "updates"
    directory.mkdir(mode=0o700)
    update_state.write(
        directory, "policy.json", dict(channel="stable", admins=[admin["id"]], policyVersion=2)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "settings_pair.mjs"
    with tempfile.TemporaryDirectory(prefix="fe-settings-") as directory:
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
            return
        delivered = []

        def intercept(url, headers, body):
            assert url == "https://api.day.app/push"
            delivered.append(True)
            return 200 if len(delivered) % 2 else 503

        with patch("codex_rc.server.notifications.post", intercept):
            asyncio.run(python_pair(home, script, prepare))
        settings = update_state.read(home / "updates", "managed-settings.json")
        if settings["period"] != "monthly" or settings["strategy"] != "notify":
            raise AssertionError("Expected both policy revisions in the isolated directory")
        if (home / "updates/job.json").exists():
            raise AssertionError("Settings must not create an update job")
        if len(delivered) != 4:
            raise AssertionError("Expected two controlled notification attempts per isolated device")


if __name__ == "__main__":
    main()
