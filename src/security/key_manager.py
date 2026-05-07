"""
Secure API Key Manager using system keyring and encryption.

This module provides secure storage for API keys using:
1. System keyring (Windows Credential Manager, macOS Keychain, Linux Secret Service)
2. Fernet symmetric encryption for additional security

Usage:
    km = KeyManager()
    km.save_api_key("deepseek", "sk-xxx")
    api_key = km.get_api_key("deepseek")
"""

import logging
from typing import Optional

try:
    import keyring
    from cryptography.fernet import Fernet
    KEYRING_AVAILABLE = True
except ImportError:
    KEYRING_AVAILABLE = False
    logging.warning("keyring or cryptography not installed. API keys will be stored in plain text.")


class KeyManager:
    """Secure API key manager using system keyring + encryption."""

    SERVICE_NAME = "LingYiNotes"

    def __init__(self):
        """Initialize the key manager."""
        self.logger = logging.getLogger(__name__)

        if not KEYRING_AVAILABLE:
            self.logger.warning("Keyring not available. Keys will not be encrypted.")
            self.cipher = None
            return

        try:
            self.cipher = self._get_or_create_cipher()
        except Exception as e:
            self.logger.error(f"Failed to initialize cipher: {e}")
            self.cipher = None

    def _get_or_create_cipher(self) -> Optional[Fernet]:
        """Get or create encryption cipher key."""
        if not KEYRING_AVAILABLE:
            return None

        try:
            # Try to get existing cipher key
            key = keyring.get_password(self.SERVICE_NAME, "cipher_key")

            if not key:
                # Generate new cipher key
                key = Fernet.generate_key().decode()
                keyring.set_password(self.SERVICE_NAME, "cipher_key", key)
                self.logger.info("Generated new encryption key")

            return Fernet(key.encode())
        except Exception as e:
            self.logger.error(f"Failed to get/create cipher: {e}")
            return None

    def save_api_key(self, provider: str, api_key: str) -> bool:
        """
        Save API key securely.

        Args:
            provider: Provider name (e.g., "deepseek", "openai")
            api_key: The API key to save

        Returns:
            bool: True if saved successfully, False otherwise
        """
        if not api_key:
            self.logger.warning("Empty API key provided")
            return False

        try:
            if KEYRING_AVAILABLE and self.cipher:
                # Encrypt and save to keyring
                encrypted = self.cipher.encrypt(api_key.encode())
                keyring.set_password(
                    self.SERVICE_NAME,
                    f"api_key_{provider}",
                    encrypted.decode()
                )
                self.logger.info(f"API key for {provider} saved securely")
            else:
                # Fallback: save to keyring without encryption
                if KEYRING_AVAILABLE:
                    keyring.set_password(
                        self.SERVICE_NAME,
                        f"api_key_{provider}",
                        api_key
                    )
                    self.logger.warning(f"API key for {provider} saved without encryption")
                else:
                    self.logger.error("Cannot save API key: keyring not available")
                    return False

            return True
        except Exception as e:
            self.logger.error(f"Failed to save API key for {provider}: {e}")
            return False

    def get_api_key(self, provider: str) -> str:
        """
        Get API key securely.

        Args:
            provider: Provider name (e.g., "deepseek", "openai")

        Returns:
            str: The API key, or empty string if not found
        """
        if not KEYRING_AVAILABLE:
            self.logger.error("Cannot get API key: keyring not available")
            return ""

        try:
            encrypted = keyring.get_password(self.SERVICE_NAME, f"api_key_{provider}")

            if not encrypted:
                return ""

            if self.cipher:
                # Decrypt
                try:
                    return self.cipher.decrypt(encrypted.encode()).decode()
                except Exception:
                    # Might be unencrypted (legacy)
                    self.logger.warning(f"API key for {provider} appears to be unencrypted")
                    return encrypted
            else:
                # No cipher available, return as-is
                return encrypted

        except Exception as e:
            self.logger.error(f"Failed to get API key for {provider}: {e}")
            return ""

    def delete_api_key(self, provider: str) -> bool:
        """
        Delete API key.

        Args:
            provider: Provider name (e.g., "deepseek", "openai")

        Returns:
            bool: True if deleted successfully, False otherwise
        """
        if not KEYRING_AVAILABLE:
            self.logger.error("Cannot delete API key: keyring not available")
            return False

        try:
            keyring.delete_password(self.SERVICE_NAME, f"api_key_{provider}")
            self.logger.info(f"API key for {provider} deleted")
            return True
        except keyring.errors.PasswordDeleteError:
            self.logger.warning(f"API key for {provider} not found")
            return False
        except Exception as e:
            self.logger.error(f"Failed to delete API key for {provider}: {e}")
            return False

    def list_providers(self) -> list:
        """
        List all providers with stored API keys.

        Returns:
            list: List of provider names
        """
        # Note: keyring doesn't provide a list function
        # This is a limitation - we can only check known providers
        known_providers = ["deepseek", "openai", "anthropic"]
        available = []

        for provider in known_providers:
            if self.get_api_key(provider):
                available.append(provider)

        return available

    def migrate_from_env(self, env_key: str, provider: str) -> bool:
        """
        Migrate API key from environment variable to secure storage.

        Args:
            env_key: Environment variable name (e.g., "DEEPSEEK_API_KEY")
            provider: Provider name (e.g., "deepseek")

        Returns:
            bool: True if migrated successfully
        """
        import os

        api_key = os.environ.get(env_key)
        if not api_key:
            self.logger.warning(f"Environment variable {env_key} not found")
            return False

        if self.save_api_key(provider, api_key):
            self.logger.info(f"Migrated API key from {env_key} to secure storage")
            return True

        return False
