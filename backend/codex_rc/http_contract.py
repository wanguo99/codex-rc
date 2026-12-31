"""Security and scope declarations for the v2 OpenAPI document."""

from fastapi import HTTPException

from .events import EVENT_PATH


class SessionRequired(HTTPException):
    code = "AUTH_REQUIRED"

    def __init__(self, detail="请先登录。"):
        super().__init__(401, detail)


PUBLIC = {
    "/deployment",
    "/health/live",
    "/health/ready",
    "/auth/login",
    "/auth/account-tickets/consume",
    "/auth/register",
    "/auth/recover",
}
OPTIONAL = {"/auth/session", "/auth/logout"}


def authorization_scope(suffix):
    if suffix in PUBLIC:
        return "public"
    if suffix in OPTIONAL:
        return "optional-session"
    if suffix.startswith("/admin/"):
        return "platform-admin"
    if suffix.startswith("/targets/"):
        return "workspace/target/thread"
    return "user/workspace/device"


def declare_contract(app, version):
    original = app.openapi
    prefix = "/api/" + version
    if version != "v2":
        raise ValueError("Only API v2 is supported.")

    def schema():
        spec = original()
        if "x-codex-rc-events" in spec:
            return spec
        spec["x-codex-rc-events"] = {
            "path": EVENT_PATH,
            "contract": "events-" + version + ".json",
        }
        spec["x-error-codes"] = {
            "AUTH_REQUIRED": "Refresh the authenticated device or sign in.",
            "RESULT_UNKNOWN": "Reconcile the same operationId before another mutation.",
            "STALE_SCOPE": "Refresh the authorized target and connection epoch.",
            "PROJECT_DIRECTORY_VERSION_REQUIRED": "Refresh the client and select files with the directory version from control.",
            "PROJECT_DIRECTORY_CHANGED": "Stop the upload queue. Check the project directory and select files again.",
            "READING_POSITION_CHANGED": "Read the latest revision before saving a newer position.",
            "READING_SYNC_DISABLED": "Stop reading and writing positions until sync is enabled.",
            "TARGET_READ_UNAVAILABLE": "Retry this target while retaining the other targets.",
            "RECENT_AUTH_REQUIRED": "Confirm the current account before retrying the authorized action.",
            "INVALID_REQUEST": "Correct the request parameters.",
        }
        cookie = {
            "type": "apiKey",
            "in": "cookie",
            "name": "__Host-rc-login-{port}",
            "description": "Secure, HttpOnly, SameSite=Strict browser session.",
        }
        schemes = spec["components"].setdefault("securitySchemes", {})
        schemes["WebSession"] = cookie
        spec["x-rc-browser-login"] = {
            "cookiePath": "/",
            "context": "__Host-rc-browser-{port}",
            "loginVersion": "X-RC-Login",
            "description": "Shared browser login. Read auth/session before login. Login conflicts require explicit logout.",
        }
        security = [{"WebSession": []}]
        for path, methods in spec["paths"].items():
            if not path.startswith(prefix + "/"):
                continue
            suffix = path[len(prefix) :]
            for method, op in methods.items():
                if method not in {"get", "post", "delete", "patch", "put", "head"}:
                    continue
                op["security"] = (
                    [] if suffix in PUBLIC else ([{}] + security if suffix in OPTIONAL else security)
                )
                op["x-authorization-scope"] = authorization_scope(suffix)
                parameters = op.setdefault("parameters", [])
                if method not in {"get", "head"}:
                    parameters.append(
                        {
                            "in": "header",
                            "name": "Origin",
                            "required": True,
                            "schema": {"type": "string"},
                            "description": "Configured HTTPS origin. Required for every mutation and login.",
                        }
                    )
                if suffix not in PUBLIC | OPTIONAL and not any(
                    p.get("name", "").lower() == "x-rc-device" for p in parameters
                ):
                    parameters.append(
                        {
                            "in": "header",
                            "name": "X-RC-Device",
                            "required": True,
                            "schema": {"type": "string"},
                            "description": "Expected authenticated device. Checked against the session before accessing the protected resource.",
                        }
                    )
                if not parameters:
                    op.pop("parameters", None)
        return spec

    app.openapi = schema
