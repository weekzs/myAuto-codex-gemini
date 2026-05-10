import unittest

from src.licensing.account_client import AccountResult
from src.licensing.account_manager import AccountManager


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


class AccountManagerTests(unittest.TestCase):
    def test_login_stores_session_and_username(self):
        def ok_login(**_kwargs):
            return AccountResult(True, "登录成功。", session_token="token-a", username="user-a")

        settings = FakeSettings({"account_api_base_url": "http://local/api/v1/account"})
        manager = AccountManager(settings=settings, machine_id="machine-a", login_client=ok_login)

        result = manager.login_with_result("user-a", "secret123")

        self.assertTrue(result.ok)
        self.assertEqual(settings.values["account_session_token_v1"], "token-a")
        self.assertEqual(settings.values["account_username"], "user-a")
        self.assertTrue(manager.is_logged_in())

    def test_invalid_session_clears_saved_login(self):
        def invalid_verify(**_kwargs):
            return AccountResult(False, "登录状态已失效。", error_code="invalid_session")

        settings = FakeSettings(
            {
                "account_api_base_url": "http://local/api/v1/account",
                "account_session_token_v1": "token-a",
                "account_username": "user-a",
            }
        )
        manager = AccountManager(settings=settings, machine_id="machine-a", verify_client=invalid_verify)

        result = manager.verify_session_with_result()

        self.assertFalse(result.ok)
        self.assertEqual(settings.values["account_session_token_v1"], "")
        self.assertEqual(settings.values["account_username"], "")

    def test_network_error_keeps_saved_login_for_retry(self):
        def network_error(**_kwargs):
            return AccountResult(False, "无法连接账号服务。", error_code="network_error")

        settings = FakeSettings(
            {
                "account_api_base_url": "http://local/api/v1/account",
                "account_session_token_v1": "token-a",
                "account_username": "user-a",
            }
        )
        manager = AccountManager(settings=settings, machine_id="machine-a", verify_client=network_error)

        result = manager.verify_session_with_result()

        self.assertFalse(result.ok)
        self.assertEqual(settings.values["account_session_token_v1"], "token-a")
        self.assertEqual(settings.values["account_username"], "user-a")


if __name__ == "__main__":
    unittest.main()
