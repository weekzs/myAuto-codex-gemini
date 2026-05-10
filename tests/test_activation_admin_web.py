import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from src.licensing.activation_server import create_app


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
    return create_app(
        db_path=Path(tmp) / "activation.sqlite3",
        private_key_pem=private_pem,
        export_dir=Path(tmp) / "exports",
    )


def _register(client: TestClient, username: str, password: str = "secret123"):
    return client.post(
        "/admin/api/register",
        json={"username": username, "password": password},
    )


def _login(client: TestClient, username: str, password: str = "secret123"):
    return client.post(
        "/admin/api/login",
        json={"username": username, "password": password},
    )


def _first_csv_code(path: str) -> str:
    with Path(path).open("r", encoding="utf-8", newline="") as f:
        return next(csv.reader(f))[0]


class ActivationAdminWebTests(unittest.TestCase):
    def test_first_user_is_enabled_admin_and_second_user_waits_for_enable(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(_app(tmp, private_pem)) as client:
                first = _register(client, "owner")
                self.assertTrue(first.json()["ok"])
                self.assertTrue(first.json()["enabled"])
                self.assertTrue(_login(client, "owner").json()["ok"])

                second = _register(client, "helper")
                self.assertTrue(second.json()["ok"])
                self.assertFalse(second.json()["enabled"])
                with TestClient(_app(tmp, private_pem)) as disabled_client:
                    disabled_login = _login(disabled_client, "helper")
                self.assertFalse(disabled_login.json()["ok"])
                self.assertEqual(disabled_login.json()["error_code"], "disabled_user")

                users = client.get("/admin/api/users").json()["users"]
                helper_id = next(user["id"] for user in users if user["username"] == "helper")
                enable = client.post(f"/admin/api/users/{helper_id}/enable")
                self.assertTrue(enable.json()["ok"])

                with TestClient(_app(tmp, private_pem)) as helper_client:
                    self.assertTrue(_login(helper_client, "helper").json()["ok"])

    def test_new_login_invalidates_old_session_for_same_account(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            app = _app(tmp, private_pem)
            with TestClient(app) as client_a, TestClient(app) as client_b:
                _register(client_a, "owner")
                self.assertTrue(_login(client_a, "owner").json()["ok"])
                self.assertEqual(client_a.get("/admin/api/me").status_code, 200)

                self.assertTrue(_login(client_b, "owner").json()["ok"])
                self.assertEqual(client_b.get("/admin/api/me").status_code, 200)
                self.assertEqual(client_a.get("/admin/api/me").status_code, 401)

    def test_admin_api_requires_login(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(_app(tmp, private_pem)) as client:
                self.assertEqual(client.get("/admin/api/codes").status_code, 401)
                redirect = client.get("/admin", follow_redirects=False)
                self.assertEqual(redirect.status_code, 302)
                self.assertEqual(redirect.headers["location"], "/admin/login")

    def test_generate_codes_writes_exact_csv_rows_and_no_raw_codes_in_db(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "activation.sqlite3"
            with TestClient(
                create_app(
                    db_path=db_path,
                    private_key_pem=private_pem,
                    export_dir=Path(tmp) / "exports",
                )
            ) as client:
                _register(client, "owner")
                _login(client, "owner")

                response = client.post(
                    "/admin/api/codes/generate",
                    json={"count": 10, "prefix": "TST", "note": "batch"},
                )
                payload = response.json()
                self.assertTrue(payload["ok"])
                csv_path = Path(payload["csv_path"])
                with csv_path.open("r", encoding="utf-8", newline="") as f:
                    rows = list(csv.reader(f))

                self.assertEqual(len(rows), 10)
                self.assertTrue(all(len(row) == 1 for row in rows))
                self.assertTrue(all(row[0].startswith("TST-") for row in rows))
                download = client.get(payload["download_url"])
                self.assertEqual(download.status_code, 200)
                downloaded_rows = list(csv.reader(io.StringIO(download.text)))
                self.assertEqual(len(downloaded_rows), 10)

                conn = sqlite3.connect(db_path)
                try:
                    columns = {row[1] for row in conn.execute("PRAGMA table_info(redeem_codes)")}
                finally:
                    conn.close()
                self.assertNotIn("code", columns)
                self.assertNotIn("redeem_code", columns)
                self.assertNotIn(rows[0][0].encode("utf-8"), db_path.read_bytes())

    def test_generated_code_activation_is_one_time_and_same_machine_idempotent(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(_app(tmp, private_pem)) as client:
                _register(client, "owner")
                _login(client, "owner")
                generated = client.post(
                    "/admin/api/codes/generate",
                    json={"count": 1, "prefix": "LYN", "note": ""},
                ).json()
                code = _first_csv_code(generated["csv_path"])

                first = client.post(
                    "/api/v1/activate",
                    json={
                        "redeem_code": code,
                        "machine_id": "machine-a",
                        "product_id": "myAuto-notes-v6.0",
                        "app_version": "6.1.0",
                    },
                ).json()
                repeat = client.post(
                    "/api/v1/activate",
                    json={
                        "redeem_code": code,
                        "machine_id": "machine-a",
                        "product_id": "myAuto-notes-v6.0",
                        "app_version": "6.1.0",
                    },
                ).json()
                other = client.post(
                    "/api/v1/activate",
                    json={
                        "redeem_code": code,
                        "machine_id": "machine-b",
                        "product_id": "myAuto-notes-v6.0",
                        "app_version": "6.1.0",
                    },
                ).json()

                self.assertTrue(first["ok"])
                self.assertTrue(repeat["ok"])
                self.assertEqual(other["error_code"], "already_redeemed")

    def test_disabled_code_cannot_activate(self):
        private_pem, _public_pem = _key_pair()
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(_app(tmp, private_pem)) as client:
                _register(client, "owner")
                _login(client, "owner")
                generated = client.post(
                    "/admin/api/codes/generate",
                    json={"count": 1, "prefix": "BAN", "note": ""},
                ).json()
                code = _first_csv_code(generated["csv_path"])
                code_id = client.get("/admin/api/codes").json()["codes"][0]["id"]

                disabled = client.post(
                    f"/admin/api/codes/{code_id}/disable",
                    json={"reason": "refund"},
                )
                self.assertTrue(disabled.json()["ok"])

                activation = client.post(
                    "/api/v1/activate",
                    json={
                        "redeem_code": code,
                        "machine_id": "machine-a",
                        "product_id": "myAuto-notes-v6.0",
                        "app_version": "6.1.0",
                    },
                ).json()
                self.assertFalse(activation["ok"])
                self.assertEqual(activation["error_code"], "disabled_code")


if __name__ == "__main__":
    unittest.main()
