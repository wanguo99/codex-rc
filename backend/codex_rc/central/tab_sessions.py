"""Route private browser sessions through validated, isolated tab prefixes."""

import re

COOKIE_PREFIX = "codex_rc_central_session_"
TAB_PREFIX = "/api/v2/tabs/"
_SLOT = re.compile(r"[0-9a-f]{32}")


def tab_slot(connection):
    return connection.scope.get("rc_tab_slot")


def cookie_name(connection):
    return COOKIE_PREFIX + connection.scope["rc_tab_slot"]


def cookie_path(connection):
    return TAB_PREFIX + connection.scope["rc_tab_slot"]


def session_token(connection):
    return connection.cookies.get(cookie_name(connection)) if tab_slot(connection) else None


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
