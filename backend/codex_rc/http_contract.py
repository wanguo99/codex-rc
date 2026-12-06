"""Security and scope declarations shared by the two generated OpenAPI descriptions."""

from fastapi import HTTPException


class SessionRequired(HTTPException):
    code = "AUTH_REQUIRED"

    def __init__(self, detail="请先登录。"):
        super().__init__(401, detail)


class UnknownReplay(HTTPException):
    code = "RESULT_UNKNOWN"

    def __init__(self):
        super().__init__(409, "操作结果未知，请按原操作 ID 核对。")


PUBLIC = {
    "/deployment",
    "/health/live",
    "/health/ready",
    "/auth/login",
    "/auth/pair",
    "/auth/ssh",
    "/auth/account-tickets/consume",
    "/auth/register",
    "/auth/recover",
}
OPTIONAL = {"/auth/session", "/auth/logout"}


def authorization_scope(suffix, central):
    if suffix in PUBLIC:
        return "public"
    if suffix in OPTIONAL:
        return "optional-session"
    if not central:
        return "local-device/permission/allowed-thread"
    if suffix.startswith("/admin/"):
        return "platform-admin"
    if suffix.startswith("/targets/"):
        return "workspace/target/thread"
    return "user/workspace/device"


def declare_contract(app, version):
    original = app.openapi
    prefix = "/api/" + version
    central = version == "v2"

    def schema():
        spec = original()
        if "x-codex-rc-events" in spec:
            return spec
        spec["x-codex-rc-events"] = {"path": prefix + "/events", "contract": "events-" + version + ".json"}
        spec["x-error-codes"] = {
            "AUTH_REQUIRED": "Refresh the authenticated device or sign in.",
            "RESULT_UNKNOWN": "Reconcile the same operationId before another mutation.",
            **(
                {
                    "STALE_SCOPE": "Refresh the authorized target and connection epoch.",
                    "TARGET_READ_UNAVAILABLE": "Retry this target while retaining the other targets.",
                    "RECENT_AUTH_REQUIRED": "Confirm the current account before retrying the authorized action.",
                }
                if central
                else {}
            ),
            "INVALID_REQUEST": "Correct the request parameters.",
        }
        cookie = {
            "type": "apiKey",
            "in": "cookie",
            "name": "codex_rc_central_session" if central else "codex_rc_session",
            "description": "Secure, HttpOnly, SameSite=Strict browser session.",
        }
        schemes = spec["components"].setdefault("securitySchemes", {})
        schemes["WebSession"] = cookie
        if central:
            spec["x-rc-tab-sessions"] = {
                "prefix": "/api/v2/tabs/{slot}",
                "slotPattern": "^[0-9a-f]{32}$",
                "cookieName": "codex_rc_central_session_{slot}",
                "cookiePath": "/api/v2/tabs/{slot}",
                "description": "Optional alternate routing prefix for all v2 API and event paths except browser-shared push. The same schemas and authorization apply; the selector is not a credential. No default-session fallback.",
            }
        security = [{"WebSession": []}]
        if not central:
            schemes["SharedOwner"] = {
                **cookie,
                "name": "codex_rc_central_session",
                "description": "Combined deployment only. Requires the explicitly configured Local owner.",
            }
            security.append({"SharedOwner": []})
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
                op["x-authorization-scope"] = authorization_scope(suffix, central)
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
                            "required": False,
                            "schema": {"type": "string"},
                            "description": "Expected authenticated device. Checked against the session before accessing the protected resource.",
                        }
                    )
                if not parameters:
                    op.pop("parameters", None)
        return spec

    app.openapi = schema
