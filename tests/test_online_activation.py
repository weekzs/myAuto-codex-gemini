import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.licensing.activation_client import ActivationResult
from src.licensing.activation_server import ActivationService, add_redeem_code
from src.licensing.activation_token import issue_activation_token
from src.licensing.license_manager import LicenseManager


class FakeSettings:
    def __init__(self, values=None):
        self.values = dict(values or {})
        self.saved = False

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value

    def save(self):
        self.saved = True


def _key_pair():
    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_pem, public_pem


class OnlineActivationTests(unittest.TestCase):
    def test_is_activated_requires_valid_token_for_this_machine(self):
        private_pem, public_pem = _key_pair()
        token = issue_activation_token(
            private_pem,
            {
                "machine_id": "machine-a",
                "product_id": "myAuto-notes-v6.0",
                "issued_at": 1,
                "redeem_code_id": "code-1",
            },
        )
        settings = FakeSettings(
            {
                "activation_token_v1": token,
                "activation_public_key_pem": public_pem,
            }
        )

        self.assertTrue(LicenseManager(settings=settings, machine_id="machine-a").is_activated())
        self.assertFalse(LicenseManager(settings=settings, machine_id="machine-b").is_activated())

    def test_tampered_token_is_rejected(self):
        private_pem, public_pem = _key_pair()
        token = issue_activation_token(
            private_pem,
            {
                "machine_id": "machine-a",
                "product_id": "myAuto-notes-v6.0",
                "issued_at": 1,
                "redeem_code_id": "code-1",
            },
        )
        version, payload_part, signature_part = token.split(".", 2)
        tampered_signature = ("A" if signature_part[0] != "A" else "B") + signature_part[1:]
        tampered = f"{version}.{payload_part}.{tampered_signature}"
        settings = FakeSettings(
            {
                "activation_token_v1": tampered,
                "activation_public_key_pem": public_pem,
            }
        )

        self.assertFalse(LicenseManager(settings=settings, machine_id="machine-a").is_activated())

    def test_online_failure_does_not_store_token(self):
        def failing_client(**_kwargs):
            return ActivationResult(False, "无法连接激活服务器，请检查网络后重试。", error_code="network_error")

        settings = FakeSettings({"activation_api_url": "http://activation.local/api/v1/activate"})
        manager = LicenseManager(
            settings=settings,
            machine_id="machine-a",
            activation_client=failing_client,
        )

        result = manager.activate_with_result("LYN-TEST")

        self.assertFalse(result.ok)
        self.assertNotIn("activation_token_v1", settings.values)
        self.assertFalse(settings.saved)

    def test_successful_online_activation_stores_verified_token(self):
        private_pem, public_pem = _key_pair()
        token = issue_activation_token(
            private_pem,
            {
                "machine_id": "machine-a",
                "product_id": "myAuto-notes-v6.0",
                "issued_at": 1,
                "redeem_code_id": "code-1",
            },
        )

        def ok_client(**_kwargs):
            return ActivationResult(True, "激活成功", activation_token=token)

        settings = FakeSettings(
            {
                "activation_api_url": "http://activation.local/api/v1/activate",
                "activation_public_key_pem": public_pem,
            }
        )
        manager = LicenseManager(
            settings=settings,
            machine_id="machine-a",
            activation_client=ok_client,
        )

        result = manager.activate_with_result("LYN-TEST")

        self.assertTrue(result.ok)
        self.assertEqual(settings.values["activation_token_v1"], token)
        self.assertTrue(settings.saved)
        self.assertTrue(manager.is_activated())

    def test_server_redeem_code_is_one_time_with_same_machine_idempotency(self):
        private_pem, public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "activation.sqlite3"
            add_redeem_code(db_path, "LYN-ABCD-EFGH")
            service = ActivationService(db_path, private_pem)

            first = service.activate(
                redeem_code="LYN-ABCD-EFGH",
                machine_id="machine-a",
                product_id="myAuto-notes-v6.0",
                app_version="6.1.0",
            )
            repeat_same_machine = service.activate(
                redeem_code="LYN-ABCD-EFGH",
                machine_id="machine-a",
                product_id="myAuto-notes-v6.0",
                app_version="6.1.0",
            )
            repeat_other_machine = service.activate(
                redeem_code="LYN-ABCD-EFGH",
                machine_id="machine-b",
                product_id="myAuto-notes-v6.0",
                app_version="6.1.0",
            )

            self.assertTrue(first.ok)
            self.assertTrue(repeat_same_machine.ok)
            self.assertEqual(repeat_other_machine.error_code, "already_redeemed")

            settings = FakeSettings(
                {
                    "activation_token_v1": first.activation_token,
                    "activation_public_key_pem": public_pem,
                }
            )
            self.assertTrue(LicenseManager(settings=settings, machine_id="machine-a").is_activated())


if __name__ == "__main__":
    unittest.main()
