"""Online redeem-code activation manager with local machine-bound tokens."""

from src.utils.machine_id import get_machine_id
from src.config.settings import Settings
from src.utils.logger import get_logger
from src.licensing.activation_client import ActivationResult, activate_online
from src.licensing.activation_token import DEFAULT_PUBLIC_KEY_PEM, verify_activation_token

logger = get_logger()

# ── Product ID for THIS application ──
_PRODUCT_BASE = "myAuto-notes"
_PRODUCT_VERSION = "v6.0"
_PRODUCT_ID = f"{_PRODUCT_BASE}-{_PRODUCT_VERSION}"


class LicenseManager:
    """Manages online activation and local token verification."""

    def __init__(self, settings=None, machine_id: str | None = None, activation_client=None):
        self._settings = settings or Settings()
        self._machine_id = machine_id or ""
        self._activation_client = activation_client or activate_online
        self._last_error_message = ""
        self._last_error_code = ""
        try:
            if not self._machine_id:
                self._machine_id = get_machine_id()
        except Exception as e:
            logger.error(f"Failed to get machine ID: {e}")

    # ── Core license ──

    @staticmethod
    def get_product_id() -> str:
        """Return the product ID this app validates against."""
        return _PRODUCT_ID

    def get_machine_id(self) -> str:
        """Return current machine's ID string."""
        return self._machine_id

    def get_last_error(self) -> tuple[str, str]:
        """Return the latest activation error as (code, message)."""
        return self._last_error_code, self._last_error_message

    def _public_key_pem(self) -> str:
        return str(self._settings.get("activation_public_key_pem", "") or "").strip() or DEFAULT_PUBLIC_KEY_PEM

    def _activation_url(self) -> str:
        return str(self._settings.get("activation_api_url", "") or "").strip()

    def is_activated(self) -> bool:
        """Check if the app is activated for this machine."""
        try:
            token = str(self._settings.get("activation_token_v1", "") or "").strip()
            if not token:
                return False
            result = verify_activation_token(
                token,
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
                public_key_pem=self._public_key_pem(),
            )
            return result.ok
        except Exception as e:
            logger.error(f"License check failed: {e}")
            return False

    def is_usable(self) -> bool:
        """软件是否可用：仅已激活。"""
        return self.is_activated()

    def activate_with_result(self, redeem_code: str) -> ActivationResult:
        """
        Redeem a code online and store the returned machine-bound token.
        """
        self._last_error_code = ""
        self._last_error_message = ""
        try:
            result = self._activation_client(
                activation_url=self._activation_url(),
                redeem_code=redeem_code.strip(),
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
                app_version=Settings.APP_VERSION,
            )
            if not result.ok:
                self._last_error_code = result.error_code
                self._last_error_message = result.message
                logger.warning(f"Activation failed: {result.error_code}")
                return result

            verify_result = verify_activation_token(
                result.activation_token,
                machine_id=self._machine_id,
                product_id=_PRODUCT_ID,
                public_key_pem=self._public_key_pem(),
            )
            if not verify_result.ok:
                message = "激活服务器返回的授权令牌无效。"
                self._last_error_code = verify_result.error
                self._last_error_message = message
                logger.warning(f"Activation token rejected: {verify_result.error}")
                return ActivationResult(False, message, error_code=verify_result.error)

            self._settings.set("activation_token_v1", result.activation_token)
            self._settings.save()
            logger.info("License activated successfully.")
            return result
        except Exception as e:
            logger.error(f"Activation error: {e}")
            self._last_error_code = "activation_error"
            self._last_error_message = "激活失败，请稍后重试。"
            return ActivationResult(False, self._last_error_message, error_code=self._last_error_code)

    def activate(self, redeem_code: str) -> bool:
        """Compatibility wrapper used by older UI code."""
        return self.activate_with_result(redeem_code).ok
