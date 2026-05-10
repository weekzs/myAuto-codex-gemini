"""HTTP client for online redeem-code activation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests


@dataclass
class ActivationResult:
    ok: bool
    message: str
    activation_token: str = ""
    error_code: str = ""


def activate_online(
    *,
    activation_url: str,
    redeem_code: str,
    machine_id: str,
    product_id: str,
    app_version: str,
    timeout: float = 12.0,
) -> ActivationResult:
    """Redeem a code against the activation API."""
    if not activation_url:
        return ActivationResult(False, "未配置激活服务器地址", error_code="missing_url")

    payload = {
        "redeem_code": redeem_code,
        "machine_id": machine_id,
        "product_id": product_id,
        "app_version": app_version,
    }

    try:
        response = requests.post(activation_url, json=payload, timeout=timeout)
    except requests.RequestException:
        return ActivationResult(False, "无法连接激活服务器，请检查网络后重试。", error_code="network_error")

    try:
        data: dict[str, Any] = response.json()
    except ValueError:
        return ActivationResult(False, "激活服务器返回异常，请稍后重试。", error_code="bad_response")

    if response.status_code >= 500:
        return ActivationResult(False, "激活服务器暂时不可用，请稍后重试。", error_code="server_error")

    if not data.get("ok"):
        return ActivationResult(
            False,
            str(data.get("message") or "兑换码无效，请检查后重试。"),
            error_code=str(data.get("error_code") or "invalid_code"),
        )

    token = str(data.get("activation_token") or "")
    if not token:
        return ActivationResult(False, "激活服务器未返回授权令牌。", error_code="missing_token")

    return ActivationResult(True, str(data.get("message") or "激活成功"), activation_token=token)
