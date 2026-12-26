"""Authenticated HTTP fixtures using the same canonical paths as the browser."""

import httpx
from fastapi.testclient import TestClient

PREFIX = "/api/v2"
COOKIE = "__Host-rc-login-6202"


def login_cookie(app):
    return f"__Host-rc-login-{app.state.cookie_port}"


def bind(client, app, kwargs):
    if any(k.lower() == "x-rc-device" for k in kwargs.get("headers") or {}):
        return
    token = client.cookies.get(login_cookie(app))
    if token:
        identity = app.state.auth.identity(token)
        if identity:
            kwargs["headers"] = {"X-RC-Device": identity.device_id, **(kwargs.get("headers") or {})}


class BrowserClient(TestClient):
    def request(self, method, url, **kwargs):
        if str(url).endswith("/auth/login"):
            info = self.get(PREFIX + "/auth/session").json()
            kwargs["headers"] = {
                "X-RC-Login": info.get("loginVersion", "occupied"),
                **(kwargs.get("headers") or {}),
            }
        bind(self, self.app, kwargs)
        return super().request(method, url, **kwargs)


class AsyncBrowserClient(httpx.AsyncClient):
    async def request(self, method, url, **kwargs):
        if str(url).endswith("/auth/login"):
            info = (await self.get(PREFIX + "/auth/session")).json()
            kwargs["headers"] = {
                "X-RC-Login": info.get("loginVersion", "occupied"),
                **(kwargs.get("headers") or {}),
            }
        bind(self, self._transport.app, kwargs)
        return await super().request(method, url, **kwargs)
