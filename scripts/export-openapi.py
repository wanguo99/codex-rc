#!/usr/bin/env python3
"""Export the public HTTP v1 contract from an offline synthetic app."""

import json
from pathlib import Path
from codex_rc.config import Config
from codex_rc.sessions import SessionManager
from codex_rc.web import create_app


def main():
    config = Config(
        Path("/unused"),
        "synthetic-schema-only",
        frozenset({"https://localhost:6201"}),
        Path("/unused"),
        Path("/unused"),
        Path("/unused"),
    )
    manager = SessionManager(config.socket)
    app = create_app(config, manager, autostart=False)
    try:
        schema = app.openapi()
        schema["paths"] = {
            path: value for path, value in schema["paths"].items() if path.startswith("/api/v1/")
        }
        path = Path(__file__).resolve().parents[1] / "docs/api-v1.json"
        path.write_text(json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    finally:
        app.state.auth.close()


if __name__ == "__main__":
    main()
