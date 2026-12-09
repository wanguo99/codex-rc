import json
import os
import socket
import ssl
import threading
import unittest
from pathlib import Path
from queue import Queue
from urllib.request import ProxyHandler, HTTPSHandler, build_opener
from unittest.mock import patch

from codex_rc.desktop_service import DesktopSettings, run_service
from codex_rc.platform import temporary_state_directory


class DesktopServiceTests(unittest.TestCase):
    def setUp(self):
        self.state = self.enterContext(temporary_state_directory("desktop-service-"))
        environment = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_RC_")}
        self.enterContext(patch.dict(os.environ, environment, clear=True))

    def check_ready(self, settings):
        stop, events, errors = threading.Event(), Queue(), []

        def run():
            try:
                run_service(settings, stop, lambda event, value: events.put(event))
            except Exception as exc:
                errors.append(exc)
                events.put("failed")

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        received = []
        try:
            while not received or received[-1] != "ready":
                event = events.get(timeout=12)
                if event == "failed":
                    raise errors[0]
                received.append(event)
            opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl._create_unverified_context()))
            with opener.open(f"{settings.url}/api/v2/health/ready", timeout=5) as response:
                self.assertEqual(json.load(response), {"mode": "central", "status": "ready"})
            with opener.open(f"{settings.url}/api/v2/auth/session", timeout=5) as response:
                self.assertEqual(
                    json.load(response).get("publicRegistration", False), settings.public_registration
                )
        finally:
            stop.set()
            thread.join(timeout=12)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        return received

    def test_starts_reuses_existing_account_and_stops(self):
        with socket.socket() as available:
            available.bind(("127.0.0.1", 0))
            port = available.getsockname()[1]
        settings = DesktopSettings(self.state, port, public_registration=True)
        self.assertEqual(self.check_ready(settings), ["password", "certificate", "ready"])
        self.assertEqual(
            self.check_ready(DesktopSettings(self.state, port)),
            ["certificate", "ready"],
        )
        self.assertNotIn("CODEX_RC_PORT", os.environ)

    def test_port_conflict_leaves_initial_credentials_uncreated(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            settings = DesktopSettings(self.state, port)
            with self.assertRaisesRegex(OSError, f"Cannot listen on 127.0.0.1:{port}"):
                run_service(settings, threading.Event(), lambda *_: self.fail("unexpected startup event"))
        self.assertFalse((self.state / "central.sqlite3").exists())

    def test_relative_paths_and_invalid_ports_are_rejected(self):
        with self.assertRaises(ValueError):
            DesktopSettings(Path("relative"))
        for port in (0, 1023, 65536, "6202"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                DesktopSettings(self.state, port)
