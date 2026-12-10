"""Read-only HTTPS verification of the running service against this package."""

import json
import re
import ssl
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from .central.config import CentralConfig


def require(condition, message):
    if not condition:
        raise ValueError(message)


async def verify_service(config: CentralConfig):
    dist = config.frontend
    context = ssl.create_default_context(cafile=str(config.tls_cert))
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    index = (dist / "index.html").read_bytes()
    assets = {path.decode() for path in re.findall(rb'(?:src|href)="(/assets/[^"\s]+)"', index)}
    retained = {item["name"] for item in json.loads((dist / "portable-release.json").read_text())["retained"]}
    assets.update(
        "/assets/" + path.name
        for path in (dist / "assets").iterdir()
        if path.suffix in {".js", ".css"} and path.name not in retained
    )
    for extension in (".js", ".css"):
        sample = next(
            (
                name
                for name in sorted(retained)
                if name.startswith("SessionWorkspace-") and name.endswith(extension)
            ),
            None,
        )
        if sample:
            assets.add("/assets/" + sample)

    def get(origin, path, expected=200):
        try:
            with opener.open(
                Request(origin + path, headers={"Accept-Encoding": "identity"}), timeout=12
            ) as response:
                require(response.status == expected, "Unexpected HTTP status")
                return response.read()
        except HTTPError as error:
            require(error.code == expected, f"Unexpected HTTP status {error.code}")
            return b""

    for number, origin in enumerate(sorted(config.origins), 1):
        require(b'"status":"ready"' in get(origin, "/api/v2/health/ready"), "RC not ready")
        require(get(origin, "/") == index and get(origin, "/central/") == index, "Unexpected static release")
        get(origin, "/api/v2/targets", 401)
        get(origin, "/api/v1/threads", 404)
        require(get(origin, "/sw.js") == (dist / "sw.js").read_bytes(), "Unexpected service worker")
        for path in sorted(assets):
            require(get(origin, path) == (dist / path.lstrip("/")).read_bytes(), "Unexpected public asset")
        try:
            async with connect(
                origin.replace("https://", "wss://", 1) + "/api/v2/events",
                ssl=context,
                origin=origin,
                open_timeout=12,
                proxy=None,
            ):
                raise ValueError("Anonymous WebSocket accepted")
        except InvalidStatus as error:
            require(error.response.status_code == 403, "Unexpected WebSocket status")
        print(f"PASS HTTPS origin {number}: readiness, anonymous HTTP/WSS, {len(assets)} assets", flush=True)
    require(bool(config.origins), "No configured HTTPS origins")
