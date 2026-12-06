"""Isolate explicitly selected browser workspaces using path-scoped HttpOnly cookies.

The slot is an opaque routing selector, not an authentication credential. Scoped
URLs are distinct even on older servers (which reject them rather than fall back
to the default browser session). The same authorization handlers serve both.
"""

import re

COOKIE = "codex_rc_central_session"
TAB_PREFIX = "/api/v2/tabs/"
_SLOT = re.compile(r"[0-9a-f]{32}")


def tab_slot(connection):
    return connection.scope.get("rc_tab_slot")


def cookie_name(connection):
    slot = tab_slot(connection)
    return f"{COOKIE}_{slot}" if slot else COOKIE


def cookie_path(connection):
    slot = tab_slot(connection)
    return TAB_PREFIX + slot if slot else "/"


def session_token(connection):
    return connection.cookies.get(cookie_name(connection))


class TabSessionRouting:
    """Route a validated tab prefix into the existing API without fallback."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            path = scope["path"]
            if path.startswith(TAB_PREFIX):
                slot, separator, suffix = path[len(TAB_PREFIX) :].partition("/")
                if _SLOT.fullmatch(slot) and separator and suffix and not suffix.startswith("tabs/"):
                    canonical = "/api/v2/" + suffix
                    scope = dict(scope, path=canonical, raw_path=canonical.encode("utf-8"), rc_tab_slot=slot)
        await self.app(scope, receive, send)
