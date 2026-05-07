# -*- coding: utf-8 -*-
"""测试授权码生成和验证"""

import sys
import io
import hmac
import hashlib

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# 配置（必须与应用一致）
SECRET_KEY = "myAuto-license-secret-key-2024-lingyi"
PRODUCT_BASE = "myAuto-notes"
PRODUCT_VERSION = "v5.0"
PRODUCT_ID = f"{PRODUCT_BASE}-{PRODUCT_VERSION}"


def generate_license(machine_id: str, product_id: str) -> str:
    """生成授权码"""
    message = f"{machine_id}:{product_id}"
    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{machine_id}:{product_id}:{signature}"


def validate_license(license_code: str, machine_id: str, product_id: str) -> bool:
    """验证授权码"""
    parts = license_code.strip().split(":")
    if len(parts) != 3:
        return False

    lic_machine_id, lic_product_id, lic_signature = parts

    # 检查机器码和产品ID
    if lic_machine_id != machine_id:
        print(f"❌ 机器码不匹配: {lic_machine_id} != {machine_id}")
        return False

    if lic_product_id != product_id:
        print(f"❌ 产品ID不匹配: {lic_product_id} != {product_id}")
        return False

    # 验证签名
    message = f"{machine_id}:{product_id}"
    expected_signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if lic_signature != expected_signature:
        print(f"❌ 签名不匹配")
        print(f"   期望: {expected_signature}")
        print(f"   实际: {lic_signature}")
        return False

    return True


# 测试
print("=" * 60)
print("授权码生成和验证测试")
print("=" * 60)
print(f"SECRET_KEY: {SECRET_KEY}")
print(f"PRODUCT_ID: {PRODUCT_ID}")
print()

# 使用测试机器码
test_machine_id = "771be93825643d7c90f4c9493e617d150738067e4ef829b5e791fe4eca14121d"
print(f"测试机器码: {test_machine_id}")
print()

# 生成授权码
license_code = generate_license(test_machine_id, PRODUCT_ID)
print(f"生成的授权码:")
print(license_code)
print()

# 验证授权码
print("验证授权码...")
is_valid = validate_license(license_code, test_machine_id, PRODUCT_ID)
print(f"验证结果: {'✅ 有效' if is_valid else '❌ 无效'}")
print()

# 测试你的授权码
print("=" * 60)
print("测试现有授权码")
print("=" * 60)
existing_license = "771be93825643d7c90f4c9493e617d150738067e4ef829b5e791fe4eca14121d:myAuto-notes-v5.0:de21930c7e341f593b9f4d15d1c5762334ff18481424bb82e292567434fd481b"
print(f"授权码: {existing_license}")
print()
is_valid = validate_license(existing_license, test_machine_id, PRODUCT_ID)
print(f"验证结果: {'✅ 有效' if is_valid else '❌ 无效'}")
