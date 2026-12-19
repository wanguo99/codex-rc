"""Route test clients through an isolated tab, including the real cookie path."""

from urllib.parse import urlsplit
import httpx
from fastapi.testclient import TestClient
from codex_rc.central.tab_sessions import COOKIE_PREFIX, TAB_PREFIX

SLOT = "e" * 32
PREFIX = TAB_PREFIX + SLOT
COOKIE = COOKIE_PREFIX + SLOT


class ScopedRequests:
    def build_request(self, method, url, **kwargs):
        parts = urlsplit(str(url))
        path = parts.path
        if path.startswith("/api/v2/") and not path.startswith(TAB_PREFIX):
            url = parts._replace(path=PREFIX + path[len("/api/v2") :]).geturl()
        return super().build_request(method, url, **kwargs)


class TabClient(ScopedRequests, TestClient):
    pass


class AsyncTabClient(ScopedRequests, httpx.AsyncClient):
    pass
