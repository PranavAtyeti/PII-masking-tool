import os
import unittest
from unittest.mock import patch

from app.deployment_settings import (
    guest_access_enabled,
    public_registration_enabled,
    refresh_cookie_secure,
)


class DeploymentSettingsTests(unittest.TestCase):
    def test_development_keeps_registration_and_guest_defaults(self):
        with patch.dict(os.environ, {"PRIVY_ENVIRONMENT": "development"}, clear=False):
            os.environ.pop("PRIVY_ALLOW_PUBLIC_REGISTRATION", None)
            os.environ.pop("PRIVY_ALLOW_GUEST_ACCESS", None)
            self.assertTrue(public_registration_enabled())
            self.assertTrue(guest_access_enabled())

    def test_production_disables_registration_and_guest_by_default(self):
        with patch.dict(os.environ, {"PRIVY_ENVIRONMENT": "production"}, clear=False):
            os.environ.pop("PRIVY_ALLOW_PUBLIC_REGISTRATION", None)
            os.environ.pop("PRIVY_ALLOW_GUEST_ACCESS", None)
            self.assertFalse(public_registration_enabled())
            self.assertFalse(guest_access_enabled())

    def test_explicit_access_switches_are_respected(self):
        with patch.dict(
            os.environ,
            {
                "PRIVY_ENVIRONMENT": "production",
                "PRIVY_ALLOW_PUBLIC_REGISTRATION": "true",
                "PRIVY_ALLOW_GUEST_ACCESS": "true",
            },
        ):
            self.assertTrue(public_registration_enabled())
            self.assertTrue(guest_access_enabled())

    def test_refresh_cookie_is_secure_in_production_and_cannot_be_disabled(self):
        with patch.dict(os.environ, {"PRIVY_ENVIRONMENT": "production"}, clear=False):
            os.environ.pop("PRIVY_REFRESH_COOKIE_SECURE", None)
            self.assertTrue(refresh_cookie_secure())
            os.environ["PRIVY_REFRESH_COOKIE_SECURE"] = "false"
            with self.assertRaises(RuntimeError):
                refresh_cookie_secure()


if __name__ == "__main__":
    unittest.main()
