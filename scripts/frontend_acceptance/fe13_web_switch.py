"""Exercise A -> B -> A on one temporary Python installation and browser profile.

PYTHONPATH=.local/fe017-b/backend:scripts .venv/bin/python -B \
    scripts/frontend_acceptance/fe13_web_switch.py .local/fe017-a .local/fe017-b
Inputs are the two fe13_lab builds. Each run creates new credentials and a new private database.
"""

import argparse
import asyncio
from base64 import b64encode
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from codex_rc.passwords import hash_password
from codex_rc.server import web
from codex_rc.server.config import ServerConfig
from fixture_tls import certificate
from obs03_page import serve
import runtime_pair


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def source(lab, group):
    info = json.loads((lab / "fe13-source.json").read_text())
    check(info["group"] == group, "Wrong frontend projection")
    dist = lab / "frontend/dist"
    shell = (dist / "index.html").read_bytes()
    (entry,) = re.findall(rb'<script[^>]*type="module"[^>]*src="(/assets/index-[\w-]+\.js)"', shell)
    path = entry.decode()
    return (
        dist,
        info,
        dict(
            entry=path,
            shell=sha256(shell).hexdigest(),
            module=sha256((dist / path[1:]).read_bytes()).hexdigest(),
        ),
    )


def persisted(database, app, revision, theme):
    with app.state.repository.db() as db:
        (identity,) = db.execute("SELECT user_id, device_id FROM web_sessions")
        check(
            db.execute("SELECT count(*) FROM users").fetchone()[0] == 1,
            "Unexpected account",
        )
        check(
            db.execute("SELECT count(*) FROM devices").fetchone()[0] == 1,
            "Unexpected device",
        )
    state = database.with_name(database.name + ".personal.sqlite3")
    with closing(sqlite3.connect(state.as_uri() + "?mode=ro", uri=True)) as db:
        (row,) = db.execute("SELECT user, data FROM appearance")
        data = json.loads(row[1])
        check(
            row[0] == identity[0]
            and data["revision"] == revision
            and data["settings"]["theme"] == theme
            and data["settings"]["chatWidth"] == 73,
            "Unexpected persisted preference",
        )
    return tuple(identity)


async def verify(home, a, b, listener):
    check(
        Path(web.__file__).resolve().is_relative_to(b / "backend"),
        "Use B's projected Python backend",
    )
    old, new = source(a, "A"), source(b, "B")
    check(
        all(old[1][k] == new[1][k] for k in ("backend", "backendTree")),
        "Different backend inputs",
    )
    check(old[2]["entry"] != new[2]["entry"], "Expected different Vite entries")
    cert, key = certificate(home)
    public = x509.load_pem_x509_certificate(cert.read_bytes()).public_key()
    spki = public.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    pin = b64encode(sha256(spki).digest()).decode("ascii")
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"https://127.0.0.1:{port}"
    database = home / "private.sqlite3"
    session_key, password = os.urandom(32), secrets.token_urlsafe(24)
    child = await asyncio.create_subprocess_exec(
        "node",
        Path(__file__).with_suffix(".mjs"),
        b / "frontend",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        for step, (dist, info, expected) in enumerate((old, new, old)):
            config = ServerConfig(database, session_key, frozenset({origin}), cert, key, dist, port=port)
            app = web.create_app(config)
            request = dict(step=step, **expected)
            if step == 0:
                app.state.repository.bootstrap_admin("admin", hash_password(password))
                request.update(port=port, pin=pin, password=password)
            # The parent keeps the ephemeral port reserved between real ASGI restarts.
            with listener.dup() as sock:
                async with serve(app, sock, cert, key):
                    with patch.object(runtime_pair, "DIST", dist):
                        actual = await runtime_pair.verify_dist(origin, cert)
                    check(
                        all(info[k] == v for k, v in actual.items()),
                        "Published assets differ from build",
                    )
                    child.stdin.write((json.dumps(request) + "\n").encode())
                    await child.stdin.drain()
                    line = await asyncio.wait_for(child.stdout.readline(), 45)
                    check(line, "Browser stopped before reporting")
                    result = json.loads(line)
                    check(
                        result.get("step") == step and result.get("ok"),
                        f"Browser failed at step {step} ({result.get('stage')}, line {result.get('line')})",
                    )
                    state = persisted(
                        database,
                        app,
                        min(step + 1, 2),
                        "light" if step == 0 else "dark",
                    )
                    if step == 0:
                        first = state
                    check(state == first, "Stored identity changed")
                    print(
                        json.dumps(
                            dict(
                                result,
                                group=info["group"],
                                frontend=info["frontend"],
                                backend=info["backend"],
                                **actual,
                            )
                        ),
                        flush=True,
                    )
        child.stdin.close()
        check(await asyncio.wait_for(child.wait(), 10) == 0, "Browser did not finish")
    finally:
        if child.returncode is None:
            child.terminate()
            await child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="fe-web-switch-") as root,
        socket.socket() as listener,
    ):
        asyncio.run(verify(Path(root), args.a.resolve(), args.b.resolve(), listener))
