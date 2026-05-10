"""User account login manager for the desktop client."""

from src.config.settings import Settings
from src.licensing.account_client import (
    AccountResult,
    login_account,
    logout_account,
    register_account,
    verify_account_session,
)
from src.utils.logger import get_logger
from src.utils.machine_id import get_machine_id

logger = get_logger()

_PRODUCT_BASE = "myAuto-notes"
_PRODUCT_VERSION = "v6.0"
_PRODUCT_ID = f"{_PRODUCT_BASE}-{_PRODUCT_VERSION}"


class AccountManager:
    def __init__(
        self,
        settings=None,
        machine_id: str | None = None,
        register_client=None,
        login_client=None,
        verify_client=None,
        logout_client=None,
    ):
        self._settings = settings or Settings()
        self._machine_id = machine_id or ""
        self._register_client = register_client or register_account
        self._login_client = login_client or login_account
        self._verify_client = verify_client or verify_account_session
        self._logout_client = logout_client or logout_account
        self._last_error_message = ""
        self._last_error_code = ""
        try:
            if not self._machine_id:
                self._machine_id = get_machine_id()
        except Exception as e:
            logger.error(f"Failed to get machine ID: {e}")

    @staticmethod
    def get_product_id() -> str:
        return _PRODUCT_ID

    def get_machine_id(self) -> str:
        return self._machine_id

    def get_username(self) -> str:
        return str(self._settings.get("account_username", "") or "").strip()

    def get_last_error(self) -> tuple[str, str]:
        return self._last_error_code, self._last_error_message

    def _account_base_url(self) -> str:
        return str(self._settings.get("account_api_base_url", "") or "").strip()

    def _session_token(self) -> str:
        return str(self._settings.get("account_session_token_v1", "") or "").strip()

    def has_saved_session(self) -> bool:
        return bool(self._session_token() and self.get_username())

    def is_logged_in(self) -> bool:
        """Return whether a saved login exists. Online verification happens before generation."""
        return self.has_saved_session()

    def _store_session(self, result: AccountResult) -> None:
        self._settings.set("account_session_token_v1", result.session_token)
        self._settings.set("account_username", result.username)
        self._settings.save()

    def clear_session(self) -> None:
        self._settings.set("account_session_token_v1", "")
        self._settings.set("account_username", "")
        self._settings.save()

    def _remember_error(self, result: AccountResult) -> AccountResult:
        self._last_error_code = result.error_code
        self._last_error_message = result.message
        return result

    def register_with_result(self, username: str, password: str, redeem_code: str) -> AccountResult:
        self._last_error_code = ""
        self._last_error_message = ""
        try:
            result = self._register_client(
                account_api_base_url=self._account_base_url(),
                username=username.strip(),
                password=password,
                redeem_code=redeem_code.strip(),
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
                app_version=Settings.APP_VERSION,
            )
            if result.ok:
                self._store_session(result)
                logger.info("Account registered and logged in.")
            return self._remember_error(result)
        except Exception as e:
            logger.error(f"Account register error: {e}")
            return self._remember_error(
                AccountResult(False, "注册失败，请稍后重试。", error_code="account_error")
            )

    def login_with_result(self, username: str, password: str) -> AccountResult:
        self._last_error_code = ""
        self._last_error_message = ""
        try:
            result = self._login_client(
                account_api_base_url=self._account_base_url(),
                username=username.strip(),
                password=password,
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
                app_version=Settings.APP_VERSION,
            )
            if result.ok:
                self._store_session(result)
                logger.info("Account logged in.")
            return self._remember_error(result)
        except Exception as e:
            logger.error(f"Account login error: {e}")
            return self._remember_error(
                AccountResult(False, "登录失败，请稍后重试。", error_code="account_error")
            )

    def verify_session_with_result(self) -> AccountResult:
        self._last_error_code = ""
        self._last_error_message = ""
        token = self._session_token()
        if not token:
            return self._remember_error(AccountResult(False, "请先登录账号。", error_code="not_logged_in"))
        try:
            result = self._verify_client(
                account_api_base_url=self._account_base_url(),
                session_token=token,
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
            )
            if result.ok and result.username:
                self._settings.set("account_username", result.username)
                self._settings.save()
            elif result.error_code not in ("network_error", "server_error", "missing_url"):
                self.clear_session()
            return self._remember_error(result)
        except Exception as e:
            logger.error(f"Account session verify error: {e}")
            return self._remember_error(
                AccountResult(False, "账号校验失败，请稍后重试。", error_code="account_error")
            )

    def logout_with_result(self) -> AccountResult:
        token = self._session_token()
        try:
            result = self._logout_client(
                account_api_base_url=self._account_base_url(),
                session_token=token,
            )
        except Exception as e:
            logger.error(f"Account logout error: {e}")
            result = AccountResult(False, "退出登录失败，请稍后重试。", error_code="account_error")
        self.clear_session()
        return self._remember_error(result)
