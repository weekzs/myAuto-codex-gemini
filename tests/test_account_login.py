import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from src.licensing.activation_server import add_redeem_code, create_app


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


def _app(tmp: str, private_pem: str):
    db_path = Path(tmp) / "activation.sqlite3"
    return create_app(
        db_path=db_path,
        private_key_pem=private_pem,
        export_dir=Path(tmp) / "exports",
    ), db_path


def _register_payload(username: str, code: str, machine_id: str = "machine-a"):
    return {
        "username": username,
        "password": "secret123",
        "redeem_code": code,
        "machine_id": machine_id,
        "product_id": "myAuto-notes-v6.0",
        "app_version": "6.1.0",
    }


def _login_payload(username: str, machine_id: str = "machine-a"):
    return {
        "username": username,
        "password": "secret123",
        "machine_id": machine_id,
        "product_id": "myAuto-notes-v6.0",
        "app_version": "6.1.0",
    }


def _verify_payload(token: str, machine_id: str = "machine-a"):
    return {
        "session_token": token,
        "machine_id": machine_id,
        "product_id": "myAuto-notes-v6.0",
    }


class AccountLoginTests(unittest.TestCase):
    def test_redeem_code_registers_account_and_session(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app, db_path = _app(tmp, private_pem)
            add_redeem_code(db_path, "LYN-AAAA-BBBB")
            with TestClient(app) as client:
                registered = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-a", "LYN-AAAA-BBBB"),
                ).json()
                self.assertTrue(registered["ok"])
                self.assertEqual(registered["username"], "user-a")
                self.assertTrue(registered["session_token"])

                verified = client.post(
                    "/api/v1/account/session/verify",
                    json=_verify_payload(registered["session_token"]),
                ).json()
                self.assertTrue(verified["ok"])
                self.assertEqual(verified["username"], "user-a")

    def test_redeem_code_cannot_register_two_accounts(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app, db_path = _app(tmp, private_pem)
            add_redeem_code(db_path, "LYN-CCCC-DDDD")
            with TestClient(app) as client:
                first = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-a", "LYN-CCCC-DDDD"),
                ).json()
                second = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-b", "LYN-CCCC-DDDD"),
                ).json()

                self.assertTrue(first["ok"])
                self.assertFalse(second["ok"])
                self.assertEqual(second["error_code"], "code_used")

    def test_new_login_invalidates_old_session(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app, db_path = _app(tmp, private_pem)
            add_redeem_code(db_path, "LYN-EEEE-FFFF")
            with TestClient(app) as client:
                registered = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-a", "LYN-EEEE-FFFF"),
                ).json()
                old_token = registered["session_token"]
                logged_in = client.post(
                    "/api/v1/account/login",
                    json=_login_payload("user-a", machine_id="machine-b"),
                ).json()
                new_token = logged_in["session_token"]

                old_verify = client.post(
                    "/api/v1/account/session/verify",
                    json=_verify_payload(old_token),
                ).json()
                new_verify = client.post(
                    "/api/v1/account/session/verify",
                    json=_verify_payload(new_token, machine_id="machine-b"),
                ).json()

                self.assertEqual(old_verify["error_code"], "session_replaced")
                self.assertTrue(new_verify["ok"])

    def test_copied_session_fails_on_another_machine(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app, db_path = _app(tmp, private_pem)
            add_redeem_code(db_path, "LYN-GGGG-HHHH")
            with TestClient(app) as client:
                registered = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-a", "LYN-GGGG-HHHH"),
                ).json()
                copied = client.post(
                    "/api/v1/account/session/verify",
                    json=_verify_payload(registered["session_token"], machine_id="machine-b"),
                ).json()

                self.assertFalse(copied["ok"])
                self.assertEqual(copied["error_code"], "device_mismatch")

    def test_disabled_user_cannot_verify_session(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app, db_path = _app(tmp, private_pem)
            add_redeem_code(db_path, "LYN-IIII-JJJJ")
            with TestClient(app) as client:
                admin_register = client.post(
                    "/admin/api/register",
                    json={"username": "owner", "password": "secret123"},
                ).json()
                self.assertTrue(admin_register["ok"])
                self.assertTrue(
                    client.post(
                        "/admin/api/login",
                        json={"username": "owner", "password": "secret123"},
                    ).json()["ok"]
                )
                registered = client.post(
                    "/api/v1/account/register",
                    json=_register_payload("user-a", "LYN-IIII-JJJJ"),
                ).json()
                users = client.get("/admin/api/app-users").json()["users"]
                user_id = next(row["id"] for row in users if row["username"] == "user-a")
                disabled = client.post(f"/admin/api/app-users/{user_id}/disable").json()
                verified = client.post(
                    "/api/v1/account/session/verify",
                    json=_verify_payload(registered["session_token"]),
                ).json()

                self.assertTrue(disabled["ok"])
                self.assertFalse(verified["ok"])
                self.assertEqual(verified["error_code"], "account_disabled")


if __name__ == "__main__":
    unittest.main()
