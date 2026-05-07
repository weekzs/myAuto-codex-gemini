#!/usr/bin/env python3
"""
Admin tool: Generate an offline license code for myAuto products.

Usage:
    python tools/generate_license.py <machine_id>

The output license code should be given to the user to paste into the
activation dialog.
"""

import hmac
import hashlib
import sys

# IMPORTANT: This MUST match the _SECRET_KEY in src/licensing/license_manager.py
SECRET_KEY = "myAuto-license-secret-key-2024-lingyi"
PRODUCT_BASE = "myAuto-notes"
DEFAULT_VERSION = "v6.0"
PRODUCT_ID = f"{PRODUCT_BASE}-{DEFAULT_VERSION}"


def generate_license(machine_id: str, product_id: str) -> str:
    """Generate permanent HMAC-SHA256 license code."""
    message = f"{machine_id}:{product_id}"
    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{machine_id}:{product_id}:{signature}"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: python {sys.argv[0]} <machine_id>")
        print(f"  PRODUCT_ID = {PRODUCT_ID}")
        sys.exit(1)

    machine_id = sys.argv[1].strip()
    code = generate_license(machine_id, PRODUCT_ID)
    print(f"\nMachine ID:   {machine_id}")
    print(f"Version:      {DEFAULT_VERSION}")
    print(f"Product ID:   {PRODUCT_ID}")
    print(f"License Code: {code}")
    print("\nGive the License Code to the user.")
