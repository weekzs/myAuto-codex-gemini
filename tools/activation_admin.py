#!/usr/bin/env python3
"""Admin CLI for activation keys and redeem codes."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(project_root / ".env")

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from src.licensing.activation_server import (
    add_redeem_code,
    generate_redeem_code,
    init_db,
)


def _default_db() -> str:
    return os.environ.get(
        "LINGYI_ACTIVATION_DB", "data/activation/activation_codes.sqlite3"
    )


def _default_export_file(prefix: str = "LYN") -> str:
    import datetime as _dt

    export_dir = Path(
        os.environ.get("LINGYI_ACTIVATION_EXPORT_DIR", "data/activation/exports")
    )
    timestamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return str(export_dir / f"{prefix}_redeem_codes_{timestamp}.csv")


def _default_private_key() -> str:
    return os.environ.get(
        "LINGYI_ACTIVATION_PRIVATE_KEY_FILE",
        "data/activation/secure/activation_private.pem",
    )


def _cmd_keypair(_args) -> int:
    key = Ed25519PrivateKey.generate()
    private_pem, public_pem = _serialize_keypair(key)
    print("PRIVATE KEY - keep only on the activation server:")
    print(private_pem)
    print("PUBLIC KEY - embed in client build/settings:")
    print(public_pem)
    return 0


def _serialize_keypair(key: Ed25519PrivateKey) -> tuple[str, str]:
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return private_pem, public_pem


def _write_text_once(path: str, content: str, force: bool) -> None:
    output = Path(path)
    if output.exists() and not force:
        raise FileExistsError(f"File already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")


def _cmd_write_keypair(args) -> int:
    if not args.force:
        for output in (args.private_output, args.public_output):
            path = Path(output)
            if path.exists():
                raise FileExistsError(f"File already exists: {path}")
    key = Ed25519PrivateKey.generate()
    private_pem, public_pem = _serialize_keypair(key)
    _write_text_once(args.private_output, private_pem, args.force)
    _write_text_once(args.public_output, public_pem, args.force)
    print(f"Wrote private key: {args.private_output}")
    print(f"Wrote public key : {args.public_output}")
    return 0


def _cmd_init_db(args) -> int:
    init_db(args.db)
    print(f"Initialized activation DB: {args.db}")
    return 0


def _cmd_generate_codes(args) -> int:
    init_db(args.db)
    pepper = os.environ.get("LINGYI_CODE_HASH_PEPPER", "")
    codes = []
    for _ in range(args.count):
        code = generate_redeem_code(prefix=args.prefix)
        add_redeem_code(args.db, code, pepper=pepper)
        codes.append(code)

    output_path = args.output or _default_export_file(args.prefix)
    if output_path:
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for code in codes:
                writer.writerow([code])
        print(f"Generated {len(codes)} codes: {output}")
    else:
        for code in codes:
            print(code)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="LingYi activation admin CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    keypair = subparsers.add_parser("keypair", help="generate an Ed25519 key pair")
    keypair.set_defaults(func=_cmd_keypair)

    write_keypair = subparsers.add_parser(
        "write-keypair",
        help="generate an Ed25519 key pair and write PEM files",
    )
    write_keypair.add_argument(
        "--private-output",
        default=_default_private_key(),
    )
    write_keypair.add_argument(
        "--public-output",
        default="data/activation/secure/activation_public.pem",
    )
    write_keypair.add_argument("--force", action="store_true")
    write_keypair.set_defaults(func=_cmd_write_keypair)

    init = subparsers.add_parser("init-db", help="initialize activation SQLite DB")
    init.add_argument("--db", default=_default_db())
    init.set_defaults(func=_cmd_init_db)

    gen = subparsers.add_parser("generate-codes", help="generate one-time redeem codes")
    gen.add_argument("--db", default=_default_db())
    gen.add_argument("--count", type=int, default=10)
    gen.add_argument("--prefix", default="LYN")
    gen.add_argument("--output", default="")
    gen.add_argument(
        "--note", default="", help="optional batch note for operator records"
    )
    gen.set_defaults(func=_cmd_generate_codes)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
