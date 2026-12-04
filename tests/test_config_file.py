"""Explicit TOML startup profiles, with no access to real Codex sessions."""

import contextlib
from datetime import datetime, timedelta, timezone
import io
import os
import re
import tomllib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from codex_rc.central.config import initialize_private_directory
from codex_rc.local_account import write_local_account
from codex_rc.__main__ import main as server_main
from codex_rc.cli import main as cli_main
from codex_rc.config_file import CENTRAL, COMMON, LOCAL, configuration_environment, read_config_file


class ConfigFileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = patch.dict(os.environ, {"HOME": str(self.root)}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.file = self.root / "profiles" / "service.toml"
        self.file.parent.mkdir()

    def profile(self, content):
        self.file.write_text(content, encoding="utf-8")
        return self.file

    def test_local_mapping_and_relative_paths(self):
        path = self.profile(
            """
mode = "local"
port = 6201
config_dir = "../private"
codex_home = "~/.codex"
socket = "run/control.sock"
auth_mode = "password"
token_file = "private/access-token"
account_file = "private/account.json"
ssh_web_socket = "private/web.sock"
tls_cert = "private/tls.crt"
tls_key = "private/tls.key"
lan_host = "192.168.1.10"
origins = ["https://localhost:6201", "https://fixture.example:6201"]
thread_allowlist = ["thread-a", "thread-b"]
workspaces = ["../projects/example", "~/workspace"]
hsts_seconds = 31536000
push_contact = "mailto:rc@example.org"
"""
        )
        mode, values = read_config_file(path)
        self.assertEqual(mode, "local")
        self.assertEqual(values["CODEX_RC_PORT"], "6201")
        self.assertEqual(Path(values["CODEX_RC_SOCKET"]), path.parent / "run/control.sock")
        self.assertEqual(Path(values["CODEX_HOME"]), self.root / ".codex")
        self.assertEqual(values["CODEX_RC_CONFIG_DIR"], str(path.parent / "../private"))
        self.assertEqual(values["CODEX_RC_THREAD_ALLOWLIST"], "thread-a,thread-b")
        self.assertEqual(values["CODEX_RC_ORIGINS"], "https://localhost:6201,https://fixture.example:6201")
        self.assertEqual(
            values["CODEX_RC_WORKSPACES"],
            os.pathsep.join((str(path.parent / "../projects/example"), str(self.root / "workspace"))),
        )
        self.assertEqual(values["CODEX_RC_PUSH_CONTACT"], "mailto:rc@example.org")
        self.assertNotIn("CODEX_RC_CENTRAL_DIR", values)
        self.assertNotIn("CODEX_RC_PORT", os.environ)

    def test_central_uses_only_central_settings(self):
        path = self.profile(
            'mode = "central"\nconfig_dir = "central-private"\npush_contact = "mailto:rc@example.org"'
        )
        mode, values = read_config_file(path)
        self.assertEqual(mode, "central")
        self.assertEqual(
            values,
            {
                "CODEX_RC_CENTRAL_DIR": str(path.parent / "central-private"),
                "CODEX_RC_CENTRAL_PUSH_CONTACT": "mailto:rc@example.org",
            },
        )

    def test_environment_override_and_cleanup(self):
        path = self.profile('mode = "central"\nport = 6202\norigins = ["https://localhost:6202"]')
        os.environ["CODEX_RC_PORT"] = "7202"
        before = dict(os.environ)
        with self.assertRaisesRegex(RuntimeError, "fixture"):
            with configuration_environment(path, None) as mode:
                self.assertEqual(mode, "central")
                self.assertEqual(os.environ["CODEX_RC_PORT"], "7202")
                self.assertEqual(os.environ["CODEX_RC_ORIGINS"], "https://localhost:6202")
                raise RuntimeError("fixture")
        self.assertEqual(dict(os.environ), before)

    def test_explicit_mode_must_match_file_and_environment(self):
        path = self.profile('mode = "central"')
        self.assertEqual(read_config_file(path, "central")[0], "central")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            read_config_file(path, "local")
        with patch.dict(os.environ, {"CODEX_RC_MODE": "local"}):
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                read_config_file(path)

    def test_no_file_preserves_legacy_mode_boundary(self):
        with configuration_environment(None, None) as mode:
            self.assertEqual(mode, "local")
        with configuration_environment(None, "central") as mode:
            self.assertEqual(mode, "central")
        with patch.dict(os.environ, {"CODEX_RC_MODE": "central"}):
            with self.assertRaisesRegex(ValueError, "explicit"):
                with configuration_environment(None, None):
                    self.fail("Implicit central startup")

    def test_invalid_files_rejected_before_start(self):
        cases = (
            "port = 6201",
            'mode = "wrong"',
            'mode = ["local"]',
            'mode = "local"\nmode = "central"',
            'mode = "local"\nport = "6201"',
            'mode = "local"\nport = true',
            'mode = "local"\nport = 0',
            'mode = "central"\nport = 65536',
            'mode = "local"\nhsts_seconds = -1',
            'mode = "local"\norigins = "https://localhost:6201"',
            'mode = "local"\norigins = ["a,b"]',
            'mode = "local"\nworkspaces = ["a:b"]',
            'mode = "local"\nsocket = ""',
            'mode = "local"\nauth_mode = "none"',
            'mode = "local"\npassword = "synthetic-secret"',
            'mode = "local"\n[environment]\nUNSUPPORTED = "x"',
            'mode = "central"\nauth_mode = "token"',
            'mode = "central"\nsocket = "/fixture.sock"',
        )
        for content in cases:
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    read_config_file(self.profile(content))
        with self.assertRaises(FileNotFoundError):
            read_config_file(self.root / "nonexistent.toml")

    def test_cli_dispatches_config_mode_and_rejects_management_flags(self):
        path = self.profile('mode = "central"')
        with patch("codex_rc.__main__.serve") as serve:
            for args in (
                ["-c", str(path)],
                ["--config", str(path)],
                ["serve", "-c", str(path)],
                ["--mode", "central", "-c", str(path)],
            ):
                self.assertEqual(cli_main(args), 0)
                serve.assert_called_with("central", check=False)
            self.assertEqual(cli_main(["-c", str(path), "--check"]), 0)
            serve.assert_called_with("central", check=True)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            cli_main(["restart", "-c", str(path)])
        self.assertEqual(error.exception.code, 2)

    def test_invalid_config_never_runs_server(self):
        with patch("codex_rc.__main__.serve") as serve:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                server_main(["-c", str(self.profile('mode = "central"')), "--mode", "local"])
            self.assertEqual(error.exception.code, 2)
            serve.assert_not_called()

    def test_check_real_private_configuration_without_starting_or_writing_state(self):
        directory = self.file.parent / "private"
        initialize_private_directory(directory)
        token = directory / "access-token"
        token.write_text("synthetic-config-test-token-only")
        token.chmod(0o600)
        write_local_account(directory / "local-account.json", "fixture", "synthetic-test-password")
        private = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "config test")])
        now = datetime.now(timezone.utc)
        certificate = (
            x509.CertificateBuilder()
            .issuer_name(name)
            .subject_name(name)
            .public_key(private.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .sign(private, hashes.SHA256())
        )
        (directory / "tls.crt").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        key_file = directory / "tls.key"
        key_file.write_bytes(
            private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        key_file.chmod(0o600)

        for mode in ("local", "central"):
            with self.subTest(mode=mode):
                path = self.profile(f'mode = "{mode}"\nconfig_dir = "private"')
                with (
                    patch("codex_rc.__main__.uvicorn.run") as run,
                    patch("codex_rc.__main__.create_app") as local_app,
                    patch("codex_rc.central.web.create_central_app") as central_app,
                    contextlib.redirect_stdout(io.StringIO()) as output,
                ):
                    self.assertEqual(cli_main(["-c", str(path), "--check"]), 0)
                    self.assertIn(f"Codex RC {mode} configuration is valid.", output.getvalue())
                    run.assert_not_called()
                    local_app.assert_not_called()
                    central_app.assert_not_called()
                self.assertFalse((directory / "central.sqlite3").exists())
                self.assertFalse((directory / "remember-sessions.sqlite3").exists())

        key_file.chmod(0o644)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli_main(["-c", str(path), "--check"])

    def test_templates_document_every_supported_field_and_default_to_comments(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        for mode, specific in (("local", LOCAL), ("central", CENTRAL)):
            with self.subTest(mode=mode):
                text = (examples / f"{mode}.toml").read_text()
                self.assertEqual(tomllib.loads(text), {})
                keys = re.findall(r"^# ([a-z_]+) = ", text, re.MULTILINE)
                self.assertEqual(sorted(keys), sorted({"mode"} | COMMON.keys() | specific.keys()))
                # Uncommenting the explicit mode is sufficient to parse a
                # profile using the defaults, without accessing private state.
                profile = self.profile(text.replace(f'# mode = "{mode}"', f'mode = "{mode}"'))
                self.assertEqual(read_config_file(profile), (mode, {}))
