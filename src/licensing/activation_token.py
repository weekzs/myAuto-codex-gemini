"""Machine-bound activation token signing and verification."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


DEFAULT_PUBLIC_KEY_PEM = """-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAfJXdc5vbRqs4lpkYZWe4CQAJq2CNS9X9Tg6muGgxscE=
-----END PUBLIC KEY-----
"""

TOKEN_VERSION = "v1"


@dataclass
class TokenValidationResult:
    ok: bool
    payload: dict[str, Any] | None = None
    error: str = ""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _canonical_json(data: dict[str, Any]) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _signed_message(payload_part: str) -> bytes:
    return f"{TOKEN_VERSION}.{payload_part}".encode("ascii")


def load_public_key(public_key_pem: str) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("activation public key must be an Ed25519 public key")
    return key


def load_private_key(private_key_pem: str) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(
        private_key_pem.encode("utf-8"),
        password=None,
    )
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("activation private key must be an Ed25519 private key")
    return key


def issue_activation_token(private_key_pem: str, payload: dict[str, Any]) -> str:
    """Sign a compact machine-bound activation token."""
    private_key = load_private_key(private_key_pem)
    payload_part = _b64url_encode(_canonical_json(payload))
    signature = private_key.sign(_signed_message(payload_part))
    return f"{TOKEN_VERSION}.{payload_part}.{_b64url_encode(signature)}"


def verify_activation_token(
    token: str,
    *,
    machine_id: str,
    product_id: str,
    public_key_pem: str | None = None,
) -> TokenValidationResult:
    """Verify token signature and bind it to the current machine/product."""
    token = (token or "").strip()
    if not token:
        return TokenValidationResult(False, error="missing_token")

    try:
        version, payload_part, signature_part = token.split(".", 2)
        if version != TOKEN_VERSION:
            return TokenValidationResult(False, error="unsupported_token_version")

        public_key = load_public_key(public_key_pem or DEFAULT_PUBLIC_KEY_PEM)
        public_key.verify(_b64url_decode(signature_part), _signed_message(payload_part))
        payload = json.loads(_b64url_decode(payload_part).decode("utf-8"))
    except (ValueError, json.JSONDecodeError, InvalidSignature):
        return TokenValidationResult(False, error="invalid_token")
    except Exception:
        return TokenValidationResult(False, error="token_verification_failed")

    if payload.get("machine_id") != machine_id:
        return TokenValidationResult(False, payload=payload, error="machine_mismatch")
    if payload.get("product_id") != product_id:
        return TokenValidationResult(False, payload=payload, error="product_mismatch")
    if not payload.get("redeem_code_id") or not payload.get("issued_at"):
        return TokenValidationResult(False, payload=payload, error="incomplete_token")

    return TokenValidationResult(True, payload=payload)
