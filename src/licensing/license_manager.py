"""
Offline license manager using HMAC-SHA256.

License flow:
1. App shows machine ID to user  (get_machine_id())
2. Developer generates license code with tools/generate_license.py
3. User enters code in ActivationDialog
4. This module validates the HMAC and machine ID match
5. Activation state is persisted in data/config.json via Settings

Each product has a unique PRODUCT_ID so that a license code generated
for one product cannot be used to activate a different product.
"""

import hmac
import hashlib

from src.utils.machine_id import get_machine_id
from src.config.settings import Settings
from src.utils.logger import get_logger

logger = get_logger()

# Shared secret -- must match tools/generate_license.py
_SECRET_KEY = "myAuto-license-secret-key-2024-lingyi"

# ── Product ID for THIS application ──
_PRODUCT_BASE = "myAuto-notes"
_PRODUCT_VERSION = "v6.0"
_PRODUCT_ID = f"{_PRODUCT_BASE}-{_PRODUCT_VERSION}"


def _validate_license_code(license_code: str, machine_id: str) -> bool:
    """
    Validate a license code against the given machine ID.

    Supported formats:
    1) Permanent: {machine_id}:{product_id}:{hmac_hex}
    2) Legacy timed: {machine_id}:{product_id}:{expires_at_ts}:{hmac_hex}
    Returns True if valid, False otherwise.
    """
    parts = license_code.strip().split(":")
    if len(parts) not in (3, 4):
        return False

    if len(parts) == 3:
        code_machine_id, code_product_id, code_signature = parts
        code_expires_at = None
    else:
        code_machine_id, code_product_id, code_expires_at, code_signature = parts

    if code_product_id != _PRODUCT_ID:
        return False

    if code_machine_id != machine_id:
        return False

    # Recompute expected HMAC
    if code_expires_at is None:
        message = f"{code_machine_id}:{code_product_id}"
    else:
        message = f"{code_machine_id}:{code_product_id}:{code_expires_at}"
    expected = hmac.new(
        _SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(code_signature, expected)


class LicenseManager:
    """Manages offline license activation state (no trial)."""

    def __init__(self):
        self._settings = Settings()
        self._machine_id = ""
        try:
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

    def is_activated(self) -> bool:
        """Check if the app is activated for this machine."""
        try:
            stored_code = self._settings.get("license_code", "")
            if not stored_code:
                return False
            return _validate_license_code(stored_code, self._machine_id)
        except Exception as e:
            logger.error(f"License check failed: {e}")
            return False

    def is_usable(self) -> bool:
        """软件是否可用：仅已激活。"""
        return self.is_activated()

    def activate(self, license_code: str) -> bool:
        """
        Validate and store a license code.
        Returns True on success, False on failure.
        """
        try:
            if _validate_license_code(license_code, self._machine_id):
                self._settings.set("license_code", license_code.strip())
                self._settings.save()
                logger.info("License activated successfully.")
                return True
            else:
                logger.warning("Invalid license code provided.")
                return False
        except Exception as e:
            logger.error(f"Activation error: {e}")
            return False
