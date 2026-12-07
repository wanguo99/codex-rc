import unittest
from codex_rc.notifications import valid_endpoint


class PushEndpointTests(unittest.TestCase):
    def test_endpoint_allowlist(self):
        self.assertTrue(valid_endpoint("https://fcm.googleapis.com/fcm/send/fixture"))
        self.assertFalse(valid_endpoint("https://localhost/internal"))
        self.assertFalse(valid_endpoint("http://fcm.googleapis.com/fixture"))
        self.assertFalse(valid_endpoint("https://fcm.googleapis.com.example.invalid/fixture"))
