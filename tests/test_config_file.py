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
from codex_rc.__main__ import main as server_main
from codex_rc.cli import main as cli_main
from codex_rc.config_file import FIELDS, configuration_environment, read_config_file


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

    def test_state_directory_is_relative_to_config(self):
        path = self.profile('mode = "central"\nconfig_dir = "central-private"')
        values = read_config_file(path)
        self.assertEqual(
            values,
            {
                "CODEX_RC_CENTRAL_DIR": str(path.parent / "central-private"),
            },
        )

    def test_auto_ssh_scope_is_separate_from_linux_only(self):
        path = self.profile('ssh_auto_first_use_networks = ["10.254.0.20/32"]')
        values = read_config_file(path)
        self.assertEqual(values, {"CODEX_RC_SSH_AUTO_FIRST_USE_NETWORKS": "10.254.0.20/32"})

    def test_environment_override_and_cleanup(self):
        path = self.profile('mode = "central"\nport = 6202\norigins = ["https://localhost:6202"]')
        os.environ["CODEX_RC_PORT"] = "7202"
        before = dict(os.environ)
        with self.assertRaisesRegex(RuntimeError, "fixture"):
            with configuration_environment(path):
                self.assertEqual(os.environ["CODEX_RC_PORT"], "7202")
                self.assertEqual(os.environ["CODEX_RC_ORIGINS"], "https://localhost:6202")
                raise RuntimeError("fixture")
        self.assertEqual(dict(os.environ), before)

    def test_data_directory_must_match_all_explicit_sources_before_start(self):
        first = self.file.parent / "first"
        second = self.file.parent / "second"
        path = self.profile('config_dir = "first"')
        with patch("codex_rc.__main__.serve") as serve:
            seen = []
            serve.side_effect = lambda **_: seen.append(os.environ["CODEX_RC_CENTRAL_DIR"])
            server_main(["-c", str(path), "--data-dir", str(first), "--check"])
            self.assertEqual(seen, [str(first)])
            self.assertNotIn("CODEX_RC_CENTRAL_DIR", os.environ)
            os.environ["CODEX_RC_CENTRAL_DIR"] = str(second)
            server_main(["-c", str(path), "--check"])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                server_main(["-c", str(path), "--data-dir", str(second), "--check"])
            self.assertEqual(seen, [str(first), str(second)])
            self.assertFalse(first.exists() or second.exists())

    def test_installed_profile_may_assert_the_v2_service_but_never_select_another_store(self):
        path = self.profile('mode = "central"\nconfig_dir = "first"')
        with patch.dict(os.environ, {"CODEX_RC_MODE": "central"}):
            with configuration_environment(path):
                self.assertEqual(os.environ["CODEX_RC_CENTRAL_DIR"], str(path.parent / "first"))
        for value in ("local", "combined", "invalid", ""):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    read_config_file(self.profile(f'mode = "{value}"'))
                with patch.dict(os.environ, {"CODEX_RC_MODE": value}), self.assertRaises(ValueError):
                    with configuration_environment(None):
                        self.fail("Unexpected startup")

    def test_retired_settings_fail_before_portable_initialization(self):
        from codex_rc.portable import main as portable

        state = self.root / "must-remain-absent"
        for name, value in (
            ("CODEX_RC_MODE", "local"),
            ("CODEX_RC_CONFIG_DIR", str(self.root / "retired")),
            ("CODEX_RC_AUTH_MODE", "token"),
            ("CODEX_RC_LOCAL_ENABLED", "0"),
        ):
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    portable(["--data-dir", str(state)])
                self.assertNotEqual(error.exception.code, 0)
                self.assertFalse(state.exists())

    def test_init_admin_honors_profile_and_conflict_guard(self):
        path = self.profile('config_dir = "private"')
        with patch("codex_rc.cli.init_admin") as init:
            init.side_effect = lambda: os.environ["CODEX_RC_CENTRAL_DIR"]
            self.assertEqual(cli_main(["init-admin", "-c", str(path)]), str(path.parent / "private"))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli_main(["init-admin", "-c", str(path), "--data-dir", str(self.root)]), 1)
            init.assert_called_once()

    def test_directory_based_provisioning_refuses_retired_settings_before_writes(self):
        from codex_rc.central.repository import CentralRepository
        from codex_rc.portable import main as portable

        state = self.root / "provision"
        initialize_private_directory(state)
        repository = CentralRepository(state / "central.sqlite3")
        repository.bootstrap_admin("fixture-admin", "fixture-hash")
        os.environ["CODEX_RC_CENTRAL_DIR"] = str(state)
        for name, value in (
            ("CODEX_RC_MODE", "local"),
            ("CODEX_RC_MODE", "combined"),
            ("CODEX_RC_CONFIG_DIR", str(self.root / "retired")),
            ("CODEX_RC_LOCAL_ENABLED", "0"),
        ):
            for entry in (cli_main, portable):
                with (
                    self.subTest(name=name, value=value, entry=entry),
                    patch.dict(os.environ, {name: value}),
                    contextlib.redirect_stderr(io.StringIO()),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(entry(["init-vault"]), 1)
                    self.assertFalse((state / "vault-key").exists())
                    self.assertEqual(entry(["check-socket-owners"]), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli_main(["init-vault"]), 0)
        self.assertTrue((state / "vault-key").is_file())

    def test_portable_default_profile_rejects_retired_or_empty_state_before_setup(self):
        from codex_rc.portable import main as portable

        for name, value in (("CODEX_RC_MODE", "local"), ("CODEX_RC_CENTRAL_DIR", "")):
            with (
                self.subTest(name=name),
                patch.dict(os.environ, {name: value}),
                patch("codex_rc.portable.prepared_service") as prepare,
                contextlib.redirect_stderr(io.StringIO()) as err,
                self.assertRaises(SystemExit) as failure,
            ):
                portable([])
            self.assertEqual(failure.exception.code, 2)
            self.assertIn(name, err.getvalue())
            prepare.assert_not_called()

    def test_invalid_files_rejected_before_start(self):
        cases = (
            "port = 0",
            'mode = "wrong"',
            'mode = ["local"]',
            'mode = "local"\nmode = "central"',
            'mode = "central"\nport = "6201"',
            'mode = "central"\nport = true',
            'mode = "central"\nport = 0',
            'mode = "central"\nport = 65536',
            'mode = "central"\nhsts_seconds = -1',
            'mode = "central"\norigins = "https://localhost:6201"',
            'mode = "central"\norigins = ["a,b"]',
            'mode = "local"\nworkspaces = ["a:b"]',
            'mode = "local"\nsocket = ""',
            'mode = "local"\nauth_mode = "none"',
            'mode = "local"\npassword = "synthetic-secret"',
            'mode = "local"\n[environment]\nUNSUPPORTED = "x"',
            'mode = "central"\nauth_mode = "token"',
            'mode = "central"\nsocket = "/fixture.sock"',
            'mode = "central"\nlocal_enabled = false',
            'mode = "central"\nlocal_socket = "/fixture.sock"',
            'mode = "central"\nlocal_owner_user_id = "fixture"',
            'mode = "central"\nlocal_session_db = "/fixture.sqlite3"',
            'mode = "central"\nlocal_thread_allowlist = []',
        )
        for content in cases:
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    read_config_file(self.profile(content))
        with self.assertRaises(FileNotFoundError):
            read_config_file(self.root / "nonexistent.toml")

    def test_cli_dispatches_config_and_rejects_management_flags(self):
        path = self.profile('mode = "central"')
        with patch("codex_rc.__main__.serve") as serve:
            for args in (
                ["-c", str(path)],
                ["--config", str(path)],
                ["serve", "-c", str(path)],
            ):
                self.assertEqual(cli_main(args), 0)
                serve.assert_called_with(check=False)
            self.assertEqual(cli_main(["-c", str(path), "--check"]), 0)
            serve.assert_called_with(check=True)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            cli_main(["restart", "-c", str(path)])
        self.assertEqual(error.exception.code, 2)

    def test_removed_options_never_run_the_server(self):
        from codex_rc.portable import main as portable

        with patch("codex_rc.__main__.serve") as serve:
            for entry, action in (
                (cli_main, []),
                (server_main, []),
                (portable, []),
                (cli_main, ["monitor"]),
                (cli_main, ["backup"]),
                (cli_main, ["export-audit", "--database", "missing"]),
            ):
                for value in ("local", "combined", "central"):
                    with self.subTest(entry=entry, action=action, value=value):
                        with (
                            contextlib.redirect_stderr(io.StringIO()) as output,
                            self.assertRaises(SystemExit) as error,
                        ):
                            entry([*action, "--mode", value])
                        self.assertEqual(error.exception.code, 2)
                        self.assertIn("--mode", output.getvalue())
            serve.assert_not_called()

    def test_check_real_private_configuration_without_starting_or_writing_state(self):
        directory = self.file.parent / "private"
        initialize_private_directory(directory)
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

        path = self.profile('config_dir = "private"')
        with (
            patch("codex_rc.__main__.uvicorn.run") as run,
            patch("codex_rc.central.web.create_central_app") as central_app,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(cli_main(["-c", str(path), "--check"]), 0)
            self.assertIn("Codex RC configuration is valid.", output.getvalue())
            run.assert_not_called()
            central_app.assert_not_called()
        self.assertFalse((directory / "central.sqlite3").exists())
        self.assertFalse((directory / "remember-sessions.sqlite3").exists())

        key_file.chmod(0o644)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli_main(["-c", str(path), "--check"])

    def test_custom_attachment_limits(self):
        from codex_rc.message_limits import MessageLimits

        path = self.profile('mode = "central"\nmax_image_count = 4\nmax_text_file_bytes = 2000')
        with configuration_environment(path):
            self.assertEqual(MessageLimits.from_env().image_count, 4)
            self.assertEqual(MessageLimits.from_env().text_file_bytes, 2000)
        for invalid in (
            "max_message_chars = 64001",
            "max_image_source_bytes = 0",
            "max_file_count = true",
            "max_project_file_bytes = 1073741825",
        ):
            with self.assertRaises(ValueError):
                read_config_file(self.profile(invalid))

    def test_templates_document_every_supported_field_and_default_to_comments(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        text = (examples / "central.toml").read_text()
        self.assertEqual(tomllib.loads(text), {})
        keys = re.findall(r"^# ([a-z_]+) = ", text, re.MULTILINE)
        self.assertEqual(sorted(keys), sorted(FIELDS))
        self.assertEqual(read_config_file(self.profile(text)), {})

    def test_managed_template_matches_the_publisher_state_directory(self):
        templates = Path(__file__).resolve().parents[1] / "examples/usr-local"
        service = (templates / "codex-rc.service").read_text()
        root = Path(re.search(r"^WorkingDirectory=(.+)$", service, re.MULTILINE)[1])
        expected = root / "state/central"
        profile = templates / "central.toml"
        # Publishers run from the deployment root. The service reads paths relative to its TOML.
        configured = Path(tomllib.loads(profile.read_text())["config_dir"])
        self.assertTrue(configured.is_absolute())
        self.assertEqual(configured, expected)
        self.assertEqual(Path(read_config_file(profile)["CODEX_RC_CENTRAL_DIR"]), expected)
