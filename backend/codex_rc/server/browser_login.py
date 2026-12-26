"""Browser login concurrency. A context alone never authenticates a request."""

import hashlib
import secrets
from fastapi import HTTPException


def cookie_name(connection):
    return f"__Host-rc-login-{connection.app.state.cookie_port}"


def session_token(connection):
    return connection.cookies.get(cookie_name(connection))


def browser_key(request, response=None):
    name = f"__Host-rc-browser-{request.app.state.cookie_port}"
    value = request.cookies.get(name)
    if not value or len(value) != 43:
        if response is None:
            raise HTTPException(400, "请刷新页面后再登录。")
        value = secrets.token_urlsafe(32)
        response.set_cookie(name, value, secure=True, httponly=True, samesite="strict", path="/")
    return request.app.state.auth.digest(value, "browser")


class BrowserConflict(ValueError):
    pass


def browser_version(db, key):
    row = db.execute("SELECT version FROM browser_logins WHERE browser=?", (key,)).fetchone()
    return row[0] if row else hashlib.sha256(key.encode()).hexdigest()


def claim_browser(db, key, expected, device, now):
    if (
        expected != browser_version(db, key)
        or db.execute(
            """SELECT 1 FROM browser_logins b JOIN web_sessions s ON s.device_id=b.device_id
        WHERE b.browser=? AND s.expires_at>?""",
            (key, now),
        ).fetchone()
    ):
        raise BrowserConflict
    db.execute(
        """INSERT INTO browser_logins VALUES (?,?,?,?)
        ON CONFLICT(browser) DO UPDATE SET device_id=excluded.device_id,version=excluded.version,changed=excluded.changed""",
        (key, device, secrets.token_hex(16), now),
    )
    db.execute(
        """DELETE FROM browser_logins WHERE changed<? AND NOT EXISTS
                 (SELECT 1 FROM web_sessions WHERE device_id=browser_logins.device_id)""",
        (now - 366 * 86400,),
    )


def login_response(request, token, max_age):
    from fastapi.responses import JSONResponse

    response = JSONResponse({"authenticated": True})
    name = f"__Host-rc-browser-{request.app.state.cookie_port}"
    # Both cookies end with this browser session unless persistence was requested.
    for cookie, value in ((cookie_name(request), token), (name, request.cookies[name])):
        response.set_cookie(
            cookie, value, max_age=max_age, httponly=True, secure=True, samesite="strict", path="/"
        )
    return response
