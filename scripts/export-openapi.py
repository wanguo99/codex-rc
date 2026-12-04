#!/usr/bin/env python3
"""Export both public HTTP contracts from offline synthetic applications."""

import json
import tempfile
from pathlib import Path
from codex_rc.config import Config
from codex_rc.events import event_contract
from codex_rc.sessions import SessionManager
from codex_rc.web import create_app
from codex_rc.central.config import CentralConfig
from codex_rc.central.web import create_central_app

ROOT = Path(__file__).resolve().parents[1]
ORIGINS = frozenset({"https://localhost:6201"})


def export(app, version):
    schema = app.openapi()
    schema["paths"] = {
        path: value for path, value in schema["paths"].items() if path.startswith(f"/api/{version}/")
    }
    (ROOT / "docs" / f"events-{version}.json").write_text(
        json.dumps(event_contract(version), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    (ROOT / "docs" / f"api-{version}.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


def main():
    config = Config(
        Path("/unused"),
        "synthetic-schema-only",
        ORIGINS,
        Path("/unused"),
        Path("/unused"),
        Path("/unused"),
    )
    app = create_app(config, SessionManager(config.socket), autostart=False)
    try:
        export(app, "v1")
    finally:
        app.state.auth.close()
    with tempfile.TemporaryDirectory() as directory:
        central = CentralConfig(
            Path(directory) / "state.sqlite3",
            b"x" * 32,
            ORIGINS,
            Path("/unused"),
            Path("/unused"),
            Path("/unused"),
        )
        export(create_central_app(central), "v2")


if __name__ == "__main__":
    main()
