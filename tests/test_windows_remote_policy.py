import os
import unittest
from ipaddress import ip_address
from unittest.mock import Mock, patch

import asyncssh

from codex_rc.central.config import SelfSSHConfig
from codex_rc.central.ssh_connector import ApprovedSSHBinding, WINDOWS_DEFAULT_SOCKET
from codex_rc.central.trusted_hosts import RemoteOnlySSHHosts, canonical_host_key


class WindowsRemotePolicyTests(unittest.TestCase):
    def setUp(self):
        self.remote_key = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
        self.local_key = canonical_host_key(asyncssh.generate_private_key("ssh-ed25519").export_public_key())
        self.addresses = Mock(return_value={"127.0.0.1", "192.0.2.2", "192.0.2.3"})
        self.host_key = Mock(return_value=self.local_key)
        self.mapped_address = str(ip_address("::ffff:192.0.2.3"))
        self.policy = RemoteOnlySSHHosts(
            {("192.0.2.4", 22): self.remote_key},
            {
                ("192.0.2.4", 2222): self.remote_key,
                ("192.0.2.3", 22): self.remote_key,
                ("192.0.2.5", 22): self.local_key,
                ("127.0.0.1", 22): self.local_key,
                (self.mapped_address, 22): self.remote_key,
            },
            local_addresses=self.addresses,
            local_public_key=self.host_key,
        )

    def test_exact_remote_pins_for_both_target_types(self):
        self.assertTrue(
            self.policy.allows(ApprovedSSHBinding("192.0.2.4", 22, "example", "/codex.sock", self.remote_key))
        )
        self.assertTrue(self.policy.allows(self.windows_binding("192.0.2.4", 2222)))
        self.assertFalse(self.policy.allows(self.windows_binding("192.0.2.4", 22)))
        self.host_key.return_value = None
        self.assertTrue(self.policy.allows(self.windows_binding("192.0.2.4", 2222)))

    def windows_binding(self, address, port, key=None):
        return ApprovedSSHBinding(address, port, "example", WINDOWS_DEFAULT_SOCKET, key or self.remote_key)

    def test_loopback_second_address_local_key_and_mapped_address_are_rejected(self):
        for binding in (
            self.windows_binding("127.0.0.1", 22, self.local_key),
            self.windows_binding("192.0.2.3", 22),
            self.windows_binding("192.0.2.5", 22, self.local_key),
            self.windows_binding(self.mapped_address, 22),
        ):
            self.assertFalse(self.policy.allows(binding))

    def test_rechecks_current_identity_and_refuses_incomplete_evidence(self):
        binding = self.windows_binding("192.0.2.4", 2222)
        self.assertTrue(self.policy.allows(binding))
        self.addresses.return_value.add("192.0.2.4")
        self.assertFalse(self.policy.allows(binding))
        self.addresses.return_value = set()
        self.assertFalse(self.policy.allows(binding))
        self.addresses.return_value = {"127.0.0.1"}
        self.host_key.side_effect = OSError("fixture")
        self.assertFalse(self.policy.allows(binding))

    def test_linux_self_ssh_grant_cannot_enable_local_targets_on_windows(self):
        configuration = {
            "CODEX_RC_SELF_SSH_OWNER_USER_ID": "00000000-0000-4000-8000-000000000001",
            "CODEX_RC_SELF_SSH_ENDPOINT": "127.0.0.1",
            "CODEX_RC_SELF_SSH_SOCKET": "/fixture/app-server-control.sock",
        }
        with (
            patch.dict(os.environ, configuration, clear=True),
            patch("codex_rc.central.config.sys.platform", "win32"),
            patch("codex_rc.central.config.Path", side_effect=AssertionError("unexpected path inspection")),
            self.assertRaisesRegex(ValueError, "independently verified remote SSH targets"),
        ):
            SelfSSHConfig.from_env()
