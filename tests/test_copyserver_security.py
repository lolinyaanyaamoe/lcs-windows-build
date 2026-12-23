import os
import sys
import unittest


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_ROOT = os.path.join(PROJECT_ROOT, "src")
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)

from credential_store import generate_password  # noqa: E402
from settings import Config, SettingsDialog  # noqa: E402
from uniclip import Uniclip, UniclipConfigurationError  # noqa: E402


class CopyServerSecurityTests(unittest.TestCase):
    def test_secure_defaults_are_loopback_only(self):
        config = Config()
        self.assertEqual(config.UNICLIP_LISTEN_IP, "127.0.0.1")
        self.assertEqual(config.UNICLIP_PORT, 55555)
        self.assertEqual(config.UNICLIP_ALLOWED_CIDRS, "127.0.0.1/32")
        self.assertNotIn("PASSWORD", config.to_dict())

    def test_generated_password_is_long_and_random(self):
        first = generate_password()
        second = generate_password()
        self.assertGreaterEqual(len(first), 32)
        self.assertNotEqual(first, second)

    def test_server_networks_are_normalized(self):
        result = SettingsDialog.validate_copyserver_network(
            "0.0.0.0",
            "55555",
            "192.168.50.7/24, 10.20.0.0/16",
        )
        self.assertEqual(
            result,
            ("0.0.0.0", 55555, "192.168.50.0/24,10.20.0.0/16"),
        )

    def test_invalid_server_and_client_addresses_are_rejected(self):
        with self.assertRaises((ValueError, UniclipConfigurationError)):
            Uniclip.validate_server_config("example.com", 55555, "0.0.0.0/0")
        with self.assertRaises(UniclipConfigurationError):
            Uniclip.validate_endpoint("example.com:55555")
        with self.assertRaises(UniclipConfigurationError):
            Uniclip.validate_endpoint("127.0.0.1:70000")


if __name__ == "__main__":
    unittest.main()
