"""FastAPI activation service with admin web console for one-time redeem codes."""

import csv
import hashlib
import hmac
import html
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.licensing.activation_token import issue_activation_token


DEFAULT_DB_PATH = "data/activation/activation_codes.sqlite3"
DEFAULT_EXPORT_DIR = "data/activation/exports"
SESSION_COOKIE = "lingyi_admin_session"
SESSION_TTL_SECONDS = (
    int(os.environ.get("LINGYI_ADMIN_SESSION_DAYS", "7") or "7") * 24 * 60 * 60
)
PASSWORD_ITERATIONS = 240_000


@dataclass
class ServerActivationResult:
    ok: bool
    message: str
    activation_token: str = ""
    error_code: str = ""


@dataclass
class AdminResult:
    ok: bool
    message: str
    data: dict[str, Any] | None = None
    error_code: str = ""


def normalize_redeem_code(code: str) -> str:
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def hash_redeem_code(code: str, pepper: str = "") -> str:
    normalized = normalize_redeem_code(code)
    return hashlib.sha256(f"{pepper}:{normalized}".encode("utf-8")).hexdigest()


def _now() -> int:
    return int(time.time())


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _ensure_columns(
    conn: sqlite3.Connection,
    table: str,
    columns: dict[str, str],
) -> None:
    existing = _table_columns(conn, table)
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


@contextmanager
def _open_db(db_path: str | Path, *, row_factory: bool = False):
    conn = sqlite3.connect(db_path)
    if row_factory:
        conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _open_db(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS redeem_code_batches (
                id TEXT PRIMARY KEY,
                prefix TEXT NOT NULL,
                requested_count INTEGER NOT NULL,
                note TEXT,
                created_by TEXT,
                created_at INTEGER NOT NULL,
                csv_path TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS redeem_codes (
                id TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL UNIQUE,
                created_at INTEGER NOT NULL,
                redeemed_at INTEGER,
                machine_id TEXT,
                product_id TEXT,
                last_issued_token TEXT,
                batch_id TEXT,
                disabled_at INTEGER,
                disabled_reason TEXT,
                account_user_id TEXT
            )
            """
        )
        _ensure_columns(
            conn,
            "redeem_codes",
            {
                "batch_id": "TEXT",
                "disabled_at": "INTEGER",
                "disabled_reason": "TEXT",
                "account_user_id": "TEXT",
            },
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                enabled INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                last_login_at INTEGER,
                current_session_id TEXT,
                redeem_code_id TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_sessions (
                id TEXT PRIMARY KEY,
                session_token_hash TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL,
                machine_id TEXT NOT NULL,
                product_id TEXT NOT NULL,
                app_version TEXT,
                created_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                revoked_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                enabled INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                current_session_id TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked_at INTEGER
            )
            """
        )
        conn.commit()


def add_redeem_code(
    db_path: str | Path,
    code: str,
    *,
    code_id: str | None = None,
    pepper: str = "",
    batch_id: str = "",
) -> str:
    init_db(db_path)
    code_id = code_id or secrets.token_hex(8)
    with _open_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO redeem_codes (id, code_hash, created_at, batch_id)
            VALUES (?, ?, ?, ?)
            """,
            (code_id, hash_redeem_code(code, pepper), _now(), batch_id or None),
        )
        conn.commit()
    return code_id


def generate_redeem_code(
    prefix: str = "LYN", groups: int = 4, group_size: int = 4
) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    chunks = [
        "".join(secrets.choice(alphabet) for _ in range(group_size))
        for _ in range(groups)
    ]
    return f"{prefix}-" + "-".join(chunks)


def load_private_key_from_env() -> str:
    private_key = os.environ.get("LINGYI_ACTIVATION_PRIVATE_KEY_PEM", "").strip()
    if private_key:
        return private_key.replace("\\n", "\n")

    key_path = os.environ.get("LINGYI_ACTIVATION_PRIVATE_KEY_FILE", "").strip()
    if key_path:
        return Path(key_path).read_text(encoding="utf-8")

    raise RuntimeError(
        "Missing activation private key. Set LINGYI_ACTIVATION_PRIVATE_KEY_PEM "
        "or LINGYI_ACTIVATION_PRIVATE_KEY_FILE on the server."
    )


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("ascii"),
        PASSWORD_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = str(stored or "").split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        calculated = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("ascii"),
            int(iterations),
        ).hex()
        return hmac.compare_digest(calculated, digest)
    except Exception:
        return False


def _normalize_username(username: str) -> str:
    return str(username or "").strip().lower()


def _normalize_prefix(prefix: str) -> str:
    value = "".join(ch for ch in str(prefix or "").upper() if ch.isalnum())
    return value[:12] or "LYN"


def _hash_session_token(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


class ActivationService:
    def __init__(self, db_path: str | Path, private_key_pem: str, pepper: str = ""):
        self.db_path = Path(db_path)
        self.private_key_pem = private_key_pem
        self.pepper = pepper
        init_db(self.db_path)

    def activate(
        self,
        *,
        redeem_code: str,
        machine_id: str,
        product_id: str,
        app_version: str,
    ) -> ServerActivationResult:
        normalized_code = normalize_redeem_code(redeem_code)
        machine_id = str(machine_id or "").strip()
        product_id = str(product_id or "").strip()
        app_version = str(app_version or "").strip()

        if not normalized_code or not machine_id or not product_id:
            return ServerActivationResult(
                False, "兑换码无效，请检查后重试。", error_code="invalid_code"
            )

        now = _now()
        code_hash = hash_redeem_code(normalized_code, self.pepper)

        with _open_db(self.db_path, row_factory=True) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM redeem_codes WHERE code_hash = ?",
                (code_hash,),
            ).fetchone()

            if row is None:
                conn.rollback()
                return ServerActivationResult(
                    False, "兑换码无效，请检查后重试。", error_code="invalid_code"
                )

            if row["disabled_at"]:
                conn.rollback()
                return ServerActivationResult(
                    False, "该兑换码已作废。", error_code="disabled_code"
                )

            row_machine_id = row["machine_id"] or ""
            row_product_id = row["product_id"] or ""
            if row_machine_id and row_machine_id != machine_id:
                conn.rollback()
                return ServerActivationResult(
                    False,
                    "该兑换码已被其他设备使用。",
                    error_code="already_redeemed",
                )
            if row_product_id and row_product_id != product_id:
                conn.rollback()
                return ServerActivationResult(
                    False, "兑换码无效，请检查后重试。", error_code="invalid_code"
                )

            payload = {
                "machine_id": machine_id,
                "product_id": product_id,
                "issued_at": now,
                "redeem_code_id": row["id"],
                "app_version": app_version,
            }
            token = issue_activation_token(self.private_key_pem, payload)

            conn.execute(
                """
                UPDATE redeem_codes
                SET redeemed_at = COALESCE(redeemed_at, ?),
                    machine_id = COALESCE(machine_id, ?),
                    product_id = COALESCE(product_id, ?),
                    last_issued_token = ?
                WHERE id = ?
                """,
                (now, machine_id, product_id, token, row["id"]),
            )
            conn.commit()

        return ServerActivationResult(True, "激活成功", activation_token=token)


class AdminService:
    def __init__(
        self,
        db_path: str | Path,
        pepper: str = "",
        export_dir: str | Path = DEFAULT_EXPORT_DIR,
    ):
        self.db_path = Path(db_path)
        self.pepper = pepper
        self.export_dir = Path(export_dir)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        init_db(self.db_path)

    @contextmanager
    def _connect(self):
        with _open_db(self.db_path, row_factory=True) as conn:
            yield conn

    def has_users(self) -> bool:
        with self._connect() as conn:
            return bool(conn.execute("SELECT 1 FROM admin_users LIMIT 1").fetchone())

    def register(self, username: str, password: str) -> AdminResult:
        username = _normalize_username(username)
        if len(username) < 3 or len(username) > 40:
            return AdminResult(
                False, "账号长度需要在 3-40 个字符之间。", error_code="bad_username"
            )
        if not all(ch.isalnum() or ch in "._@-" for ch in username):
            return AdminResult(
                False,
                "账号只能包含字母、数字、点、下划线、@ 和横杠。",
                error_code="bad_username",
            )
        if len(str(password or "")) < 6:
            return AdminResult(False, "密码至少需要 6 位。", error_code="bad_password")

        now = _now()
        user_id = secrets.token_hex(8)
        with self._connect() as conn:
            first_user = not bool(
                conn.execute("SELECT 1 FROM admin_users LIMIT 1").fetchone()
            )
            try:
                conn.execute(
                    """
                    INSERT INTO admin_users
                        (id, username, password_hash, role, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        username,
                        _hash_password(password),
                        "admin",
                        1 if first_user else 0,
                        now,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                return AdminResult(False, "该账号已存在。", error_code="duplicate_user")

        message = (
            "注册成功，已自动启用管理员账号。"
            if first_user
            else "注册成功，请等待管理员启用。"
        )
        return AdminResult(True, message, {"id": user_id, "enabled": first_user})

    def login(self, username: str, password: str) -> AdminResult:
        username = _normalize_username(username)
        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM admin_users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None or not _verify_password(password, row["password_hash"]):
                return AdminResult(
                    False, "账号或密码错误。", error_code="bad_credentials"
                )
            if not row["enabled"]:
                return AdminResult(
                    False, "账号尚未启用，请联系管理员。", error_code="disabled_user"
                )

            old_session = row["current_session_id"] or ""
            if old_session:
                conn.execute(
                    "UPDATE admin_sessions SET revoked_at = ? WHERE id = ?",
                    (now, old_session),
                )

            session_id = secrets.token_urlsafe(32)
            conn.execute(
                """
                INSERT INTO admin_sessions
                    (id, user_id, created_at, last_seen_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, row["id"], now, now, now + SESSION_TTL_SECONDS),
            )
            conn.execute(
                "UPDATE admin_users SET current_session_id = ? WHERE id = ?",
                (session_id, row["id"]),
            )
            conn.commit()

        return AdminResult(
            True,
            "登录成功。",
            {"session_id": session_id, "user": self.public_user(row)},
        )

    def logout(self, session_id: str) -> None:
        if not session_id:
            return
        now = _now()
        with self._connect() as conn:
            session = conn.execute(
                "SELECT * FROM admin_sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if session:
                conn.execute(
                    "UPDATE admin_sessions SET revoked_at = ? WHERE id = ?",
                    (now, session_id),
                )
                conn.execute(
                    "UPDATE admin_users SET current_session_id = NULL WHERE current_session_id = ?",
                    (session_id,),
                )
                conn.commit()

    def authenticate_session(self, session_id: str) -> dict[str, Any] | None:
        if not session_id:
            return None
        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*
                FROM admin_sessions s
                JOIN admin_users u ON u.id = s.user_id
                WHERE s.id = ?
                  AND s.revoked_at IS NULL
                  AND s.expires_at > ?
                  AND u.enabled = 1
                  AND u.current_session_id = s.id
                """,
                (session_id, now),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE admin_sessions SET last_seen_at = ? WHERE id = ?",
                (now, session_id),
            )
            conn.commit()
            return self.public_user(row)

    @staticmethod
    def public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
        }

    def list_users(self) -> list[dict[str, Any]]:
        now = _now()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    u.id,
                    u.username,
                    u.role,
                    u.enabled,
                    u.created_at,
                    EXISTS(
                        SELECT 1
                        FROM admin_sessions s
                        WHERE s.id = u.current_session_id
                          AND s.revoked_at IS NULL
                          AND s.expires_at > ?
                    ) AS online
                FROM admin_users u
                ORDER BY created_at ASC
                """,
                (now,),
            ).fetchall()
        return [
            {
                **dict(row),
                "enabled": bool(row["enabled"]),
                "online": bool(row["online"]),
            }
            for row in rows
        ]

    def enable_user(self, user_id: str, enabled: bool = True) -> AdminResult:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM admin_users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return AdminResult(False, "账号不存在。", error_code="missing_user")
            conn.execute(
                "UPDATE admin_users SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, user_id),
            )
            if not enabled:
                conn.execute(
                    "UPDATE admin_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                    (_now(), user_id),
                )
                conn.execute(
                    "UPDATE admin_users SET current_session_id = NULL WHERE id = ?",
                    (user_id,),
                )
            conn.commit()
        return AdminResult(True, "账号状态已更新。")

    def generate_codes(
        self,
        *,
        count: int,
        prefix: str,
        note: str,
        created_by: str,
    ) -> AdminResult:
        try:
            count = int(count)
        except Exception:
            count = 0
        if count < 1 or count > 10_000:
            return AdminResult(
                False, "生成数量需要在 1-10000 之间。", error_code="bad_count"
            )

        prefix = _normalize_prefix(prefix)
        batch_id = secrets.token_hex(8)
        now = _now()
        csv_path = self.export_dir / f"redeem_codes_{batch_id}_{now}.csv"
        rows = []

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO redeem_code_batches
                    (id, prefix, requested_count, note, created_by, created_at, csv_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    prefix,
                    count,
                    str(note or "").strip(),
                    created_by,
                    now,
                    str(csv_path),
                ),
            )
            for _ in range(count):
                code = generate_redeem_code(prefix=prefix)
                code_id = secrets.token_hex(8)
                conn.execute(
                    """
                    INSERT INTO redeem_codes (id, code_hash, created_at, batch_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (code_id, hash_redeem_code(code, self.pepper), now, batch_id),
                )
                rows.append((code_id, code))
            conn.commit()

        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for _code_id, code in rows:
                writer.writerow([code])

        return AdminResult(
            True,
            f"已生成 {count} 个兑换码。",
            {
                "batch_id": batch_id,
                "count": count,
                "csv_path": str(csv_path),
                "download_url": f"/admin/api/batches/{batch_id}/download",
            },
        )

    def list_codes(
        self,
        *,
        query: str = "",
        status: str = "all",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 200), 500))
        clauses = []
        params: list[Any] = []
        if query:
            like = f"%{query.strip()}%"
            clauses.append(
                "(c.id LIKE ? OR c.batch_id LIKE ? OR c.machine_id LIKE ? OR c.product_id LIKE ?)"
            )
            params.extend([like, like, like, like])
        if status == "disabled":
            clauses.append("c.disabled_at IS NOT NULL")
        elif status == "redeemed":
            clauses.append("c.redeemed_at IS NOT NULL AND c.disabled_at IS NULL")
        elif status == "unused":
            clauses.append("c.redeemed_at IS NULL AND c.disabled_at IS NULL")

        where_sql = "WHERE " + " AND ".join(clauses) if clauses else ""
        sql = f"""
            SELECT c.id, c.batch_id, c.created_at, c.redeemed_at, c.machine_id,
                   c.product_id, c.disabled_at, c.disabled_reason,
                   b.prefix, b.requested_count, b.note
            FROM redeem_codes c
            LEFT JOIN redeem_code_batches b ON b.id = c.batch_id
            {where_sql}
            ORDER BY c.created_at DESC
            LIMIT ?
        """
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def list_batches(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT b.*,
                       SUM(CASE WHEN c.redeemed_at IS NOT NULL THEN 1 ELSE 0 END) AS redeemed_count,
                       SUM(CASE WHEN c.disabled_at IS NOT NULL THEN 1 ELSE 0 END) AS disabled_count
                FROM redeem_code_batches b
                LEFT JOIN redeem_codes c ON c.batch_id = b.id
                GROUP BY b.id
                ORDER BY b.created_at DESC
                LIMIT 100
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def disable_code(self, code_id: str, reason: str = "") -> AdminResult:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM redeem_codes WHERE id = ?", (code_id,)
            ).fetchone()
            if row is None:
                return AdminResult(False, "兑换码不存在。", error_code="missing_code")
            conn.execute(
                """
                UPDATE redeem_codes
                SET disabled_at = COALESCE(disabled_at, ?),
                    disabled_reason = ?
                WHERE id = ?
                """,
                (_now(), str(reason or "管理员作废").strip(), code_id),
            )
            conn.commit()
        return AdminResult(True, "兑换码已作废。")

    def batch_csv_path(self, batch_id: str) -> Path | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT csv_path FROM redeem_code_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()
        if row is None:
            return None
        path = Path(row["csv_path"])
        return path if path.exists() else None


class AccountService:
    def __init__(self, db_path: str | Path, pepper: str = ""):
        self.db_path = Path(db_path)
        self.pepper = pepper
        init_db(self.db_path)

    @contextmanager
    def _connect(self):
        with _open_db(self.db_path, row_factory=True) as conn:
            yield conn

    def _validate_account_input(
        self, username: str, password: str
    ) -> AdminResult | None:
        username = _normalize_username(username)
        if len(username) < 3 or len(username) > 40:
            return AdminResult(
                False, "账号长度需要在 3-40 个字符之间。", error_code="bad_username"
            )
        if not all(ch.isalnum() or ch in "._@-" for ch in username):
            return AdminResult(
                False,
                "账号只能包含字母、数字、点、下划线、@ 和横杠。",
                error_code="bad_username",
            )
        if len(str(password or "")) < 6:
            return AdminResult(False, "密码至少需要 6 位。", error_code="bad_password")
        return None

    def _public_user(self, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "username": row["username"],
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "last_login_at": row["last_login_at"],
        }

    def _create_session(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: str,
        machine_id: str,
        product_id: str,
        app_version: str,
    ) -> str:
        now = _now()
        row = conn.execute(
            "SELECT current_session_id FROM app_users WHERE id = ?", (user_id,)
        ).fetchone()
        old_session = row["current_session_id"] if row else ""
        if old_session:
            conn.execute(
                "UPDATE app_sessions SET revoked_at = ? WHERE id = ?",
                (now, old_session),
            )

        session_id = secrets.token_hex(12)
        session_token = secrets.token_urlsafe(48)
        conn.execute(
            """
            INSERT INTO app_sessions
                (id, session_token_hash, user_id, machine_id, product_id, app_version,
                 created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                _hash_session_token(session_token),
                user_id,
                machine_id,
                product_id,
                app_version,
                now,
                now,
            ),
        )
        conn.execute(
            """
            UPDATE app_users
            SET current_session_id = ?, last_login_at = ?
            WHERE id = ?
            """,
            (session_id, now, user_id),
        )
        return session_token

    def register(
        self,
        *,
        username: str,
        password: str,
        redeem_code: str,
        machine_id: str,
        product_id: str,
        app_version: str,
    ) -> AdminResult:
        username = _normalize_username(username)
        validation = self._validate_account_input(username, password)
        if validation:
            return validation

        normalized_code = normalize_redeem_code(redeem_code)
        machine_id = str(machine_id or "").strip()
        product_id = str(product_id or "").strip()
        app_version = str(app_version or "").strip()
        if not normalized_code or not machine_id or not product_id:
            return AdminResult(
                False, "兑换码无效，请检查后重试。", error_code="invalid_code"
            )

        now = _now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT id FROM app_users WHERE username = ?",
                (username,),
            ).fetchone()
            if existing is not None:
                conn.rollback()
                return AdminResult(False, "该账号已存在。", error_code="duplicate_user")

            code_row = conn.execute(
                "SELECT * FROM redeem_codes WHERE code_hash = ?",
                (hash_redeem_code(normalized_code, self.pepper),),
            ).fetchone()
            if code_row is None or code_row["disabled_at"]:
                conn.rollback()
                return AdminResult(
                    False, "兑换码无效，请检查后重试。", error_code="invalid_code"
                )
            if code_row["redeemed_at"] or code_row["account_user_id"]:
                conn.rollback()
                return AdminResult(False, "该兑换码已被使用。", error_code="code_used")

            user_id = secrets.token_hex(8)
            conn.execute(
                """
                INSERT INTO app_users
                    (id, username, password_hash, enabled, created_at, redeem_code_id)
                VALUES (?, ?, ?, 1, ?, ?)
                """,
                (user_id, username, _hash_password(password), now, code_row["id"]),
            )
            conn.execute(
                """
                UPDATE redeem_codes
                SET redeemed_at = ?,
                    machine_id = ?,
                    product_id = ?,
                    account_user_id = ?
                WHERE id = ?
                """,
                (now, machine_id, product_id, user_id, code_row["id"]),
            )
            session_token = self._create_session(
                conn,
                user_id=user_id,
                machine_id=machine_id,
                product_id=product_id,
                app_version=app_version,
            )
            user_row = conn.execute(
                "SELECT * FROM app_users WHERE id = ?", (user_id,)
            ).fetchone()
            conn.commit()

        return AdminResult(
            True,
            "注册成功，已登录。",
            {
                "session_token": session_token,
                "username": username,
                "user": self._public_user(user_row),
            },
        )

    def login(
        self,
        *,
        username: str,
        password: str,
        machine_id: str,
        product_id: str,
        app_version: str,
    ) -> AdminResult:
        username = _normalize_username(username)
        machine_id = str(machine_id or "").strip()
        product_id = str(product_id or "").strip()
        app_version = str(app_version or "").strip()
        if not username or not password or not machine_id or not product_id:
            return AdminResult(False, "账号或密码错误。", error_code="bad_credentials")

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM app_users WHERE username = ?", (username,)
            ).fetchone()
            if row is None or not _verify_password(password, row["password_hash"]):
                conn.rollback()
                return AdminResult(
                    False, "账号或密码错误。", error_code="bad_credentials"
                )
            if not row["enabled"]:
                conn.rollback()
                return AdminResult(
                    False, "账号已停用，请联系管理员。", error_code="account_disabled"
                )

            session_token = self._create_session(
                conn,
                user_id=row["id"],
                machine_id=machine_id,
                product_id=product_id,
                app_version=app_version,
            )
            user_row = conn.execute(
                "SELECT * FROM app_users WHERE id = ?", (row["id"],)
            ).fetchone()
            conn.commit()

        return AdminResult(
            True,
            "登录成功。",
            {
                "session_token": session_token,
                "username": username,
                "user": self._public_user(user_row),
            },
        )

    def verify_session(
        self, *, session_token: str, machine_id: str, product_id: str
    ) -> AdminResult:
        session_token = str(session_token or "").strip()
        machine_id = str(machine_id or "").strip()
        product_id = str(product_id or "").strip()
        if not session_token:
            return AdminResult(False, "请先登录账号。", error_code="not_logged_in")

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT s.*, u.username, u.enabled, u.current_session_id, u.created_at, u.last_login_at
                FROM app_sessions s
                JOIN app_users u ON u.id = s.user_id
                WHERE s.session_token_hash = ?
                """,
                (_hash_session_token(session_token),),
            ).fetchone()
            if row is None:
                return AdminResult(
                    False, "登录状态已失效，请重新登录。", error_code="invalid_session"
                )
            if not row["enabled"]:
                return AdminResult(
                    False, "账号已停用，请联系管理员。", error_code="account_disabled"
                )
            if row["revoked_at"] or row["current_session_id"] != row["id"]:
                return AdminResult(
                    False,
                    "账号已在其他设备登录，请重新登录。",
                    error_code="session_replaced",
                )
            if row["machine_id"] != machine_id:
                return AdminResult(
                    False,
                    "登录状态与当前设备不匹配，请重新登录。",
                    error_code="device_mismatch",
                )
            if row["product_id"] != product_id:
                return AdminResult(
                    False, "登录状态无效，请重新登录。", error_code="product_mismatch"
                )

            now = _now()
            conn.execute(
                "UPDATE app_sessions SET last_seen_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            conn.commit()

        return AdminResult(
            True,
            "账号状态正常。",
            {
                "username": row["username"],
                "user": {
                    "id": row["user_id"],
                    "username": row["username"],
                    "enabled": True,
                    "created_at": row["created_at"],
                    "last_login_at": row["last_login_at"],
                },
            },
        )

    def logout(self, *, session_token: str) -> AdminResult:
        session_token = str(session_token or "").strip()
        if not session_token:
            return AdminResult(True, "已退出登录。")
        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM app_sessions WHERE session_token_hash = ?",
                (_hash_session_token(session_token),),
            ).fetchone()
            if row is not None:
                conn.execute(
                    "UPDATE app_sessions SET revoked_at = ? WHERE id = ?",
                    (now, row["id"]),
                )
                conn.execute(
                    "UPDATE app_users SET current_session_id = NULL WHERE current_session_id = ?",
                    (row["id"],),
                )
                conn.commit()
        return AdminResult(True, "已退出登录。")

    def list_users(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT u.id, u.username, u.enabled, u.created_at, u.last_login_at,
                       u.redeem_code_id, s.machine_id, s.product_id, s.last_seen_at,
                       CASE
                         WHEN s.id IS NOT NULL AND s.revoked_at IS NULL
                              AND u.current_session_id = s.id THEN 1
                         ELSE 0
                       END AS online
                FROM app_users u
                LEFT JOIN app_sessions s ON s.id = u.current_session_id
                ORDER BY u.created_at DESC
                LIMIT 200
                """
            ).fetchall()
        return [
            {
                **dict(row),
                "enabled": bool(row["enabled"]),
                "online": bool(row["online"]),
            }
            for row in rows
        ]

    def set_enabled(self, user_id: str, enabled: bool) -> AdminResult:
        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM app_users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return AdminResult(False, "用户不存在。", error_code="missing_user")
            conn.execute(
                "UPDATE app_users SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, user_id),
            )
            if not enabled:
                conn.execute(
                    "UPDATE app_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                    (now, user_id),
                )
                conn.execute(
                    "UPDATE app_users SET current_session_id = NULL WHERE id = ?",
                    (user_id,),
                )
            conn.commit()
        return AdminResult(True, "用户状态已更新。")


def _admin_page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)} - 凌一兑换码后台</title>
  <style>
    :root {{ color-scheme: light; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; }}
    body {{ margin: 0; background: #f3f6fb; color: #172033; }}
    header {{ padding: 18px 24px; background: #ffffff; border-bottom: 1px solid #dbe3ee; display: flex; justify-content: space-between; align-items: center; }}
    main {{ max-width: 1180px; margin: 22px auto; padding: 0 18px 32px; }}
    h1 {{ margin: 0; font-size: 24px; }}
    h2 {{ margin: 0 0 14px; font-size: 18px; }}
    a {{ color: #2563eb; text-decoration: none; }}
    .panel {{ background: #ffffff; border: 1px solid #dbe3ee; border-radius: 8px; padding: 18px; margin-bottom: 16px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }}
    label {{ display: block; font-size: 13px; color: #516174; margin-bottom: 6px; }}
    input, select {{ box-sizing: border-box; width: 100%; min-height: 38px; border: 1px solid #cbd6e2; border-radius: 6px; padding: 8px 10px; font-size: 14px; background: #fff; }}
    button {{ min-height: 38px; border: 0; border-radius: 6px; padding: 0 16px; color: #fff; background: #2563eb; font-weight: 600; cursor: pointer; }}
    button.secondary {{ background: #64748b; }}
    button.danger {{ background: #dc2626; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid #e5ecf4; text-align: left; vertical-align: top; }}
    th {{ color: #475569; background: #f8fafc; }}
    .row {{ display: flex; gap: 10px; align-items: end; flex-wrap: wrap; }}
    .row > div {{ min-width: 180px; flex: 1; }}
    .message {{ min-height: 22px; color: #0f766e; margin-top: 10px; }}
    .error {{ color: #b91c1c; }}
    .muted {{ color: #64748b; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: #e8f1ff; color: #1d4ed8; }}
  </style>
</head>
<body>
{body}
</body>
</html>"""


def _auth_page(mode: str) -> str:
    is_register = mode == "register"
    title = "注册管理员账号" if is_register else "管理员登录"
    api_path = "/admin/api/register" if is_register else "/admin/api/login"
    switch_href = "/admin/login" if is_register else "/admin/register"
    switch_text = "已有账号？去登录" if is_register else "没有账号？去注册"
    action_text = "注册" if is_register else "登录"
    return _admin_page(
        title,
        f"""
<main style="max-width: 520px;">
  <section class="panel" style="margin-top: 60px;">
    <h1>{title}</h1>
    <p class="muted">第一个注册账号会自动启用。后续账号需管理员启用后才能登录。</p>
    <form onsubmit="submitAuth(event)">
    <div style="margin-top: 18px;">
      <label>账号</label>
      <input id="username" autocomplete="username" placeholder="例如 admin">
    </div>
    <div style="margin-top: 12px;">
      <label>密码</label>
      <input id="password" type="password" autocomplete="current-password" placeholder="至少 6 位">
    </div>
    <div class="row" style="margin-top: 18px;">
      <button type="submit">{action_text}</button>
      <a href="{switch_href}">{switch_text}</a>
    </div>
    </form>
    <div id="message" class="message"></div>
  </section>
</main>
<script>
async function submitAuth(event) {{
  if (event) event.preventDefault();
  const message = document.getElementById('message');
  message.className = 'message';
  message.textContent = '正在提交...';
  const res = await fetch('{api_path}', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{
      username: document.getElementById('username').value,
      password: document.getElementById('password').value
    }})
  }});
  const data = await res.json();
  if (!data.ok) {{
    message.className = 'message error';
    message.textContent = data.message || '操作失败';
    return;
  }}
  message.textContent = data.message || '成功';
  setTimeout(() => window.location.href = '/admin/login', 800);
  if ('{mode}' === 'login') window.location.href = '/admin';
}}
</script>
""",
    )


def _dashboard_page() -> str:
    return _admin_page(
        "管理后台",
        """
<header>
  <div>
    <h1>凌一兑换码后台</h1>
    <div class="muted" id="me">正在加载账号...</div>
  </div>
  <button class="secondary" onclick="logout()">退出登录</button>
</header>
<main>
  <section class="panel">
    <h2>生成兑换码</h2>
    <div class="row">
      <div><label>生成数量</label><input id="count" type="number" min="1" max="10000" value="10"></div>
      <div><label>前缀</label><input id="prefix" value="LYN"></div>
      <div><label>批次备注</label><input id="note" placeholder="例如 2026-05 第一批"></div>
      <button onclick="generateCodes()">生成并导出 CSV</button>
    </div>
    <div id="generateMessage" class="message"></div>
  </section>
  <section class="grid">
    <div class="panel">
      <h2>账号管理</h2>
      <table>
        <thead><tr><th>账号</th><th>状态</th><th>在线</th><th>操作</th></tr></thead>
        <tbody id="users"></tbody>
      </table>
    </div>
    <div class="panel">
      <h2>批次记录</h2>
      <table>
        <thead><tr><th>批次</th><th>数量</th><th>已用</th><th>下载</th></tr></thead>
        <tbody id="batches"></tbody>
      </table>
    </div>
    <div class="panel">
      <h2>用户账号</h2>
      <table>
        <thead><tr><th>账号</th><th>状态</th><th>设备</th><th>操作</th></tr></thead>
        <tbody id="appUsers"></tbody>
      </table>
    </div>
  </section>
  <section class="panel">
    <h2>兑换码列表</h2>
    <div class="row" style="margin-bottom: 12px;">
      <div><label>搜索</label><input id="query" placeholder="批次、设备、兑换码ID"></div>
      <div><label>状态</label><select id="status"><option value="all">全部</option><option value="unused">未使用</option><option value="redeemed">已使用</option><option value="disabled">已作废</option></select></div>
      <button onclick="loadCodes()">查询</button>
    </div>
    <table>
      <thead><tr><th>ID</th><th>批次</th><th>状态</th><th>设备</th><th>产品</th><th>操作</th></tr></thead>
      <tbody id="codes"></tbody>
    </table>
  </section>
</main>
<script>
async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (res.status === 401) { window.location.href = '/admin/login'; return {ok:false}; }
  return await res.json();
}
function statusText(row) {
  if (row.disabled_at) return '<span class="badge">已作废</span>';
  if (row.redeemed_at) return '<span class="badge">已使用</span>';
  return '<span class="badge">未使用</span>';
}
async function loadMe() {
  const data = await api('/admin/api/me');
  if (data.ok) document.getElementById('me').textContent = '当前账号：' + data.user.username;
}
async function loadUsers() {
  const data = await api('/admin/api/users');
  const rows = (data.users || []).map(u => `<tr><td>${u.username}</td><td>${u.enabled ? '已启用' : '待启用'}</td><td>${u.online ? '在线' : '-'}</td><td>${u.enabled ? '' : `<button onclick="enableUser('${u.id}')">启用</button>`}</td></tr>`);
  document.getElementById('users').innerHTML = rows.join('') || '<tr><td colspan="4">暂无账号</td></tr>';
}
async function enableUser(id) {
  await api('/admin/api/users/' + id + '/enable', {method:'POST'});
  loadUsers();
}
async function loadBatches() {
  const data = await api('/admin/api/batches');
  const rows = (data.batches || []).map(b => `<tr><td>${b.id}<br><span class="muted">${b.note || ''}</span></td><td>${b.requested_count}</td><td>${b.redeemed_count || 0}</td><td><a href="/admin/api/batches/${b.id}/download">下载CSV</a></td></tr>`);
  document.getElementById('batches').innerHTML = rows.join('') || '<tr><td colspan="4">暂无批次</td></tr>';
}
async function loadAppUsers() {
  const data = await api('/admin/api/app-users');
  const rows = (data.users || []).map(u => {
    const action = u.enabled
      ? `<button class="danger" onclick="setAppUser('${u.id}', false)">禁用</button>`
      : `<button onclick="setAppUser('${u.id}', true)">启用</button>`;
    return `<tr><td>${u.username}<br><span class="muted">${u.redeem_code_id || ''}</span></td><td>${u.enabled ? '正常' : '已禁用'} / ${u.online ? '在线' : '离线'}</td><td>${u.machine_id || '-'}</td><td>${action}</td></tr>`;
  });
  document.getElementById('appUsers').innerHTML = rows.join('') || '<tr><td colspan="4">暂无用户</td></tr>';
}
async function setAppUser(id, enabled) {
  await api('/admin/api/app-users/' + id + (enabled ? '/enable' : '/disable'), {method:'POST'});
  loadAppUsers();
}
async function loadCodes() {
  const query = encodeURIComponent(document.getElementById('query').value);
  const status = encodeURIComponent(document.getElementById('status').value);
  const data = await api('/admin/api/codes?query=' + query + '&status=' + status);
  const rows = (data.codes || []).map(c => `<tr><td>${c.id}</td><td>${c.batch_id || '-'}</td><td>${statusText(c)}<br><span class="muted">${c.disabled_reason || ''}</span></td><td>${c.machine_id || '-'}</td><td>${c.product_id || '-'}</td><td>${c.disabled_at ? '' : `<button class="danger" onclick="disableCode('${c.id}')">作废</button>`}</td></tr>`);
  document.getElementById('codes').innerHTML = rows.join('') || '<tr><td colspan="6">暂无兑换码</td></tr>';
}
async function generateCodes() {
  const msg = document.getElementById('generateMessage');
  msg.textContent = '正在生成...';
  const data = await api('/admin/api/codes/generate', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({
      count: document.getElementById('count').value,
      prefix: document.getElementById('prefix').value,
      note: document.getElementById('note').value
    })
  });
  if (!data.ok) { msg.className = 'message error'; msg.textContent = data.message || '生成失败'; return; }
  msg.className = 'message';
  msg.innerHTML = `${data.message} <a href="${data.download_url}">下载CSV</a>`;
  loadBatches(); loadCodes();
}
async function disableCode(id) {
  const reason = prompt('作废原因', '管理员作废') || '管理员作废';
  await api('/admin/api/codes/' + id + '/disable', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({reason})});
  loadCodes(); loadBatches();
}
async function logout() {
  await api('/admin/api/logout', {method:'POST'});
  window.location.href = '/admin/login';
}
loadMe(); loadUsers(); loadBatches(); loadAppUsers(); loadCodes();
</script>
""",
    )


def create_app(
    db_path: str | Path | None = None,
    private_key_pem: str | None = None,
    export_dir: str | Path | None = None,
):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import (
        FileResponse,
        HTMLResponse,
        JSONResponse,
        RedirectResponse,
        Response,
    )
    from pydantic import BaseModel

    class ActivationRequest(BaseModel):
        redeem_code: str
        machine_id: str
        product_id: str
        app_version: str = ""

    class AccountRegisterRequest(BaseModel):
        username: str
        password: str
        redeem_code: str
        machine_id: str
        product_id: str
        app_version: str = ""

    class AccountLoginRequest(BaseModel):
        username: str
        password: str
        machine_id: str
        product_id: str
        app_version: str = ""

    class AccountVerifyRequest(BaseModel):
        session_token: str
        machine_id: str
        product_id: str

    class AccountLogoutRequest(BaseModel):
        session_token: str

    class AuthRequest(BaseModel):
        username: str
        password: str

    class GenerateCodesRequest(BaseModel):
        count: int
        prefix: str = "LYN"
        note: str = ""

    class DisableCodeRequest(BaseModel):
        reason: str = "管理员作废"

    db = db_path or os.environ.get("LINGYI_ACTIVATION_DB", DEFAULT_DB_PATH)
    key = private_key_pem or load_private_key_from_env()
    pepper = os.environ.get("LINGYI_CODE_HASH_PEPPER", "")
    exports = export_dir or os.environ.get(
        "LINGYI_ACTIVATION_EXPORT_DIR", DEFAULT_EXPORT_DIR
    )
    service = ActivationService(db, key, pepper=pepper)
    admin = AdminService(db, pepper=pepper, export_dir=exports)
    account_service = AccountService(db, pepper=pepper)
    app = FastAPI(title="LingYi Account Service")

    def current_admin(request: Request) -> dict[str, Any] | None:
        admin_key = os.environ.get("LINGYI_ADMIN_API_KEY", "").strip()
        header_key = request.headers.get("X-Admin-Key", "")
        if admin_key and hmac.compare_digest(header_key, admin_key):
            return {
                "id": "admin-key",
                "username": "admin-key",
                "role": "admin",
                "enabled": True,
                "created_at": 0,
            }
        return admin.authenticate_session(request.cookies.get(SESSION_COOKIE, ""))

    def require_admin(request: Request) -> dict[str, Any]:
        user = current_admin(request)
        if user is None:
            raise HTTPException(status_code=401, detail="未登录")
        return user

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    @app.post("/api/v1/activate")
    def activate(request: ActivationRequest):
        result = service.activate(
            redeem_code=request.redeem_code,
            machine_id=request.machine_id,
            product_id=request.product_id,
            app_version=request.app_version,
        )
        return {
            "ok": result.ok,
            "activation_token": result.activation_token,
            "error_code": result.error_code,
            "message": result.message,
        }

    @app.post("/api/v1/account/register")
    def account_register(request: AccountRegisterRequest):
        result = account_service.register(
            username=request.username,
            password=request.password,
            redeem_code=request.redeem_code,
            machine_id=request.machine_id,
            product_id=request.product_id,
            app_version=request.app_version,
        )
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            **(result.data or {}),
        }

    @app.post("/api/v1/account/login")
    def account_login(request: AccountLoginRequest):
        result = account_service.login(
            username=request.username,
            password=request.password,
            machine_id=request.machine_id,
            product_id=request.product_id,
            app_version=request.app_version,
        )
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            **(result.data or {}),
        }

    @app.post("/api/v1/account/session/verify")
    def account_verify(request: AccountVerifyRequest):
        result = account_service.verify_session(
            session_token=request.session_token,
            machine_id=request.machine_id,
            product_id=request.product_id,
        )
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            **(result.data or {}),
        }

    @app.post("/api/v1/account/logout")
    def account_logout(request: AccountLogoutRequest):
        result = account_service.logout(session_token=request.session_token)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
        }

    @app.get("/admin/register", response_class=HTMLResponse)
    def register_page():
        return HTMLResponse(_auth_page("register"))

    @app.get("/admin/login", response_class=HTMLResponse)
    def login_page():
        return HTMLResponse(_auth_page("login"))

    @app.get("/admin", response_class=HTMLResponse)
    def dashboard(request: Request):
        if current_admin(request) is None:
            return RedirectResponse("/admin/login", status_code=302)
        return HTMLResponse(_dashboard_page())

    @app.post("/admin/api/register")
    def register(request: AuthRequest):
        result = admin.register(request.username, request.password)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            **(result.data or {}),
        }

    @app.post("/admin/api/login")
    def login(request: AuthRequest):
        result = admin.login(request.username, request.password)
        payload = {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            "user": (result.data or {}).get("user"),
        }
        response = JSONResponse(payload)
        if result.ok and result.data:
            response.set_cookie(
                SESSION_COOKIE,
                result.data["session_id"],
                httponly=True,
                samesite="lax",
                max_age=SESSION_TTL_SECONDS,
                secure=os.environ.get("LINGYI_COOKIE_SECURE", "0") == "1",
            )
        return response

    @app.post("/admin/api/logout")
    def logout(request: Request):
        admin.logout(request.cookies.get(SESSION_COOKIE, ""))
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE)
        return response

    @app.get("/admin/api/me")
    def me(request: Request):
        return {"ok": True, "user": require_admin(request)}

    @app.get("/admin/api/users")
    def users(request: Request):
        require_admin(request)
        return {"ok": True, "users": admin.list_users()}

    @app.post("/admin/api/users/{user_id}/enable")
    def enable_user(user_id: str, request: Request):
        require_admin(request)
        result = admin.enable_user(user_id, True)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
        }

    @app.get("/admin/api/app-users")
    def app_users(request: Request):
        require_admin(request)
        return {"ok": True, "users": account_service.list_users()}

    @app.post("/admin/api/app-users/{user_id}/enable")
    def enable_app_user(user_id: str, request: Request):
        require_admin(request)
        result = account_service.set_enabled(user_id, True)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
        }

    @app.post("/admin/api/app-users/{user_id}/disable")
    def disable_app_user(user_id: str, request: Request):
        require_admin(request)
        result = account_service.set_enabled(user_id, False)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
        }

    @app.post("/admin/api/codes/generate")
    def generate_codes(request_body: GenerateCodesRequest, request: Request):
        user = require_admin(request)
        result = admin.generate_codes(
            count=request_body.count,
            prefix=request_body.prefix,
            note=request_body.note,
            created_by=user["id"],
        )
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
            **(result.data or {}),
        }

    @app.get("/admin/api/codes")
    def codes(request: Request, query: str = "", status: str = "all", limit: int = 200):
        require_admin(request)
        return {
            "ok": True,
            "codes": admin.list_codes(query=query, status=status, limit=limit),
        }

    @app.get("/admin/api/batches")
    def batches(request: Request):
        require_admin(request)
        return {"ok": True, "batches": admin.list_batches()}

    @app.get("/admin/api/batches/{batch_id}/download")
    def download_batch(batch_id: str, request: Request):
        require_admin(request)
        csv_path = admin.batch_csv_path(batch_id)
        if csv_path is None:
            raise HTTPException(status_code=404, detail="CSV 文件不存在")
        return FileResponse(csv_path, filename=csv_path.name, media_type="text/csv")

    @app.post("/admin/api/codes/{code_id}/disable")
    def disable_code(code_id: str, request_body: DisableCodeRequest, request: Request):
        require_admin(request)
        result = admin.disable_code(code_id, request_body.reason)
        return {
            "ok": result.ok,
            "message": result.message,
            "error_code": result.error_code,
        }

    return app


app = None
if os.environ.get("LINGYI_ACTIVATION_AUTO_APP", "1") == "1":
    try:
        app = create_app()
    except Exception:
        # Avoid failing imports in developer/test environments that have no server key.
        app = None
