"""HTTP client for user account registration and login."""

from __future__ import annotations

from dataclasses import dataclass

import requests


@dataclass
class AccountResult:
    ok: bool
    message: str
    session_token: str = ""
    username: str = ""
    error_code: str = ""


def _base_url(account_api_base_url: str) -> str:
    return str(account_api_base_url or "").strip().rstrip("/")


def _post(account_api_base_url: str, path: str, payload: dict, timeout: float) -> AccountResult:
    base = _base_url(account_api_base_url)
    if not base:
        return AccountResult(False, "未配置账号服务地址。", error_code="missing_url")
    try:
        response = requests.post(f"{base}/{path.lstrip('/')}", json=payload, timeout=timeout)
    except requests.RequestException:
        return AccountResult(False, "无法连接账号服务，请检查网络后重试。", error_code="network_error")

    try:
        data = response.json()
    except ValueError:
        return AccountResult(False, "账号服务返回异常，请稍后重试。", error_code="bad_response")

    if response.status_code >= 500:
        return AccountResult(False, "账号服务暂时不可用，请稍后重试。", error_code="server_error")

    if not data.get("ok"):
        return AccountResult(
            False,
            str(data.get("message") or "操作失败，请稍后重试。"),
            error_code=str(data.get("error_code") or "server_error"),
        )

    return AccountResult(
        True,
        str(data.get("message") or "操作成功。"),
        session_token=str(data.get("session_token") or payload.get("session_token") or ""),
        username=str(data.get("username") or payload.get("username") or ""),
    )


def register_account(
    *,
    account_api_base_url: str,
    username: str,
    password: str,
    redeem_code: str,
    machine_id: str,
    product_id: str,
    app_version: str,
    timeout: float = 12.0,
) -> AccountResult:
    return _post(
        account_api_base_url,
        "register",
        {
            "username": username,
            "password": password,
            "redeem_code": redeem_code,
            "machine_id": machine_id,
            "product_id": product_id,
            "app_version": app_version,
        },
        timeout,
    )


def login_account(
    *,
    account_api_base_url: str,
    username: str,
    password: str,
    machine_id: str,
    product_id: str,
    app_version: str,
    timeout: float = 12.0,
) -> AccountResult:
    return _post(
        account_api_base_url,
        "login",
        {
            "username": username,
            "password": password,
            "machine_id": machine_id,
            "product_id": product_id,
            "app_version": app_version,
        },
        timeout,
    )


def verify_account_session(
    *,
    account_api_base_url: str,
    session_token: str,
    machine_id: str,
    product_id: str,
    timeout: float = 12.0,
) -> AccountResult:
    return _post(
        account_api_base_url,
        "session/verify",
        {
            "session_token": session_token,
            "machine_id": machine_id,
            "product_id": product_id,
        },
        timeout,
    )


def logout_account(
    *,
    account_api_base_url: str,
    session_token: str,
    timeout: float = 12.0,
) -> AccountResult:
    return _post(
        account_api_base_url,
        "logout",
        {"session_token": session_token},
        timeout,
    )
