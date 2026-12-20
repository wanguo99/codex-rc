"""A0 static authorization inventory for the current Central HTTP/WSS contract.

This guard catches missing/new entry-point authorization during the migration.
It does not prove runtime authorization; the integration tests remain required.
"""

import ast
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "post", "put", "patch", "delete"}
# These endpoints deliberately have a distinct authentication/bootstrap
# contract. Logout and session read use the real Cookie directly.
SPECIAL = {
    ("get", "/api/v2/deployment"),
    ("get", "/api/v2/health/live"),
    ("get", "/api/v2/health/ready"),
    ("get", "/api/v2/auth/session"),
    ("post", "/api/v2/auth/login"),
    ("post", "/api/v2/auth/logout"),
    ("post", "/api/v2/auth/register"),
    ("post", "/api/v2/auth/recover"),
    ("post", "/api/v2/auth/account-tickets/consume"),
}


def routes():
    found = {}
    for path in (ROOT / "backend/codex_rc/central").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and isinstance(decorator.func.value, ast.Name)
                    and decorator.func.value.id == "app"
                    and decorator.func.attr in METHODS | {"websocket"}
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                    and isinstance(decorator.args[0].value, str)
                    and decorator.args[0].value.startswith("/api/v2/")
                ):
                    key = (decorator.func.attr, decorator.args[0].value)
                    if key in found:
                        raise AssertionError(f"Duplicate entry point: {key}")
                    found[key] = node
    return found


def named_calls(node, name):
    return [call for call in ast.walk(node) if isinstance(call, ast.Call) and ast.unparse(call.func) == name]


def true_keyword(call, name):
    return any(
        keyword.arg == name and isinstance(keyword.value, ast.Constant) and keyword.value.value is True
        for keyword in call.keywords
    )


class AuthRouteGateTests(unittest.TestCase):
    def test_all_current_v2_contract_routes_have_explicit_entry_guards(self):
        registry = routes()
        spec = json.loads((ROOT / "docs/api-v2.json").read_text())
        declared = {
            (method, path)
            for path, operations in spec["paths"].items()
            for method in operations
            if method in METHODS
        }
        actual = {key for key in registry if key[0] in METHODS}
        self.assertEqual(actual, declared)
        self.assertTrue(SPECIAL <= actual)
        for method, path in sorted(actual - SPECIAL):
            with self.subTest(method=method, path=path):
                guards = named_calls(registry[(method, path)], "require")
                self.assertTrue(guards, "Review any new authorization helper explicitly")
                self.assertTrue(any(call.args and ast.unparse(call.args[0]) == "request" for call in guards))
                if path.startswith("/api/v2/admin/"):
                    self.assertTrue(any(true_keyword(call, "admin") for call in guards))
                    if method != "get":
                        self.assertTrue(any(true_keyword(call, "recent") for call in guards))
                if path in {
                    "/api/v2/enroll-ssh",
                    "/api/v2/ssh-host-check",
                    "/api/v2/enroll-windows-ssh",
                }:
                    self.assertFalse(any(true_keyword(call, "recent") for call in guards))
                if path in {
                    "/api/v2/targets/{target_id}/connect",
                    "/api/v2/targets/{target_id}/credentials/rotate",
                } or (
                    method != "get"
                    and path
                    in {
                        "/api/v2/targets/{target_id}/credentials",
                        "/api/v2/targets/{target_id}/saved-password",
                        "/api/v2/targets/{target_id}/credentials/candidates/{candidate_id}",
                    }
                ):
                    self.assertTrue(any(true_keyword(call, "recent") for call in guards))

    def test_session_logout_and_wss_keep_independent_identity_guards(self):
        registry = routes()
        require = next(
            node
            for node in ast.walk(ast.parse((ROOT / "backend/codex_rc/central/web.py").read_text()))
            if isinstance(node, ast.FunctionDef) and node.name == "require"
        )
        for name in (
            "auth.identity",
            "session_token",
            "auth.requires_password_change",
            "auth.require_recent",
        ):
            self.assertTrue(named_calls(require, name), name)
        self.assertTrue(
            any(isinstance(node, ast.Constant) and node.value == "x-rc-device" for node in ast.walk(require))
        )
        password = registry[("post", "/api/v2/auth/password")]
        self.assertTrue(
            any(true_keyword(call, "allow_password_change") for call in named_calls(password, "require"))
        )
        for key in (("get", "/api/v2/auth/session"), ("post", "/api/v2/auth/logout")):
            node = registry[key]
            self.assertTrue(named_calls(node, "auth.identity"))
            self.assertTrue(named_calls(node, "session_token"))
        logout = registry[("post", "/api/v2/auth/logout")]
        self.assertTrue(named_calls(logout, "auth.logout"))
        self.assertTrue(named_calls(logout, "SessionRequired"))
        terminal = registry[("websocket", "/api/v2/terminal")]
        for guard in (
            "auth.identity",
            "session_token",
            "connections.reader",
            "registry.resolve",
            "manager.read_scope",
            "manager.validate_read",
        ):
            self.assertTrue(named_calls(terminal, guard))
        ws = registry[("websocket", "/api/v2/events")]
        self.assertTrue(named_calls(ws, "session_token"))
        self.assertGreaterEqual(len(named_calls(ws, "auth.identity")), 2)
        self.assertTrue(named_calls(ws, "connections.registry.require_active"))
        self.assertTrue(named_calls(ws, "connections.registry.owned"))
        self.assertTrue(named_calls(ws, "connections.permitted"))
