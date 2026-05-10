import { Hono } from "hono";
import { deleteCookie, getCookie, setCookie } from "hono/cookie";
import type { Context } from "hono";

type Bindings = {
  DB: D1Database;
  LINGYI_CODE_HASH_PEPPER?: string;
  SESSION_SECRET?: string;
  ADMIN_SESSION_DAYS?: string;
  LINGYI_PUBLIC_DOMAIN?: string;
};

type Variables = {
  adminUser?: AdminUser;
};

type AppEnv = {
  Bindings: Bindings;
  Variables: Variables;
};

type AppContext = Context<AppEnv>;

type AdminUser = {
  id: string;
  username: string;
  role: string;
  enabled: number;
};

type AppUserRow = {
  id: string;
  username: string;
  password_hash: string;
  enabled: number;
  current_session_id: string | null;
};

const ADMIN_COOKIE = "lingyi_admin_session";
const PASSWORD_ITERATIONS = 240_000;
const MAX_CODE_COUNT = 5000;
const CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

function nowSeconds(): number {
  return Math.floor(Date.now() / 1000);
}

function ok(data: Record<string, unknown> = {}) {
  return { ok: true, ...data };
}

function fail(message: string, errorCode = "server_error") {
  return { ok: false, message, error_code: errorCode };
}

function normalizeUsername(username: unknown): string {
  return String(username ?? "").trim().toLowerCase();
}

function normalizeRedeemCode(code: unknown): string {
  return String(code ?? "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "");
}

function normalizePrefix(prefix: unknown): string {
  const value = normalizeRedeemCode(prefix).slice(0, 12);
  return value || "LYN";
}

function randomId(bytes = 16): string {
  const values = new Uint8Array(bytes);
  crypto.getRandomValues(values);
  return hex(values);
}

function randomToken(bytes = 48): string {
  const values = new Uint8Array(bytes);
  crypto.getRandomValues(values);
  let binary = "";
  for (const value of values) binary += String.fromCharCode(value);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function randomCodeGroup(size = 4): string {
  const values = new Uint8Array(size);
  crypto.getRandomValues(values);
  return Array.from(values, (value) => CODE_ALPHABET[value % CODE_ALPHABET.length]).join("");
}

function generateRedeemCode(prefix: string): string {
  return `${normalizePrefix(prefix)}-${randomCodeGroup()}-${randomCodeGroup()}-${randomCodeGroup()}-${randomCodeGroup()}`;
}

function hex(bytes: ArrayBuffer | Uint8Array): string {
  const array = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  return Array.from(array, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function fromHex(value: string): Uint8Array {
  if (!/^[0-9a-f]*$/i.test(value) || value.length % 2) return new Uint8Array();
  const out = new Uint8Array(value.length / 2);
  for (let i = 0; i < out.length; i += 1) {
    out[i] = Number.parseInt(value.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

function constantTimeEqual(a: string, b: string): boolean {
  const left = fromHex(a);
  const right = fromHex(b);
  let diff = left.length ^ right.length;
  const max = Math.max(left.length, right.length);
  for (let i = 0; i < max; i += 1) {
    diff |= (left[i] ?? 0) ^ (right[i] ?? 0);
  }
  return diff === 0;
}

async function sha256(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return hex(digest);
}

async function hashRedeemCode(code: unknown, pepper = ""): Promise<string> {
  return sha256(`${pepper}:${normalizeRedeemCode(code)}`);
}

async function hashSessionToken(token: string, secret = ""): Promise<string> {
  return sha256(`${secret}:${token}`);
}

async function hashPassword(password: string): Promise<string> {
  const saltBytes = new Uint8Array(16);
  crypto.getRandomValues(saltBytes);
  const salt = hex(saltBytes);
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      hash: "SHA-256",
      salt: new TextEncoder().encode(salt),
      iterations: PASSWORD_ITERATIONS,
    },
    key,
    256,
  );
  return `pbkdf2_sha256$${PASSWORD_ITERATIONS}$${salt}$${hex(bits)}`;
}

async function verifyPassword(password: string, stored: string): Promise<boolean> {
  const [scheme, iterationText, salt, digest] = String(stored || "").split("$");
  const iterations = Number.parseInt(iterationText, 10);
  if (scheme !== "pbkdf2_sha256" || !iterations || !salt || !digest) return false;
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      hash: "SHA-256",
      salt: new TextEncoder().encode(salt),
      iterations,
    },
    key,
    256,
  );
  return constantTimeEqual(hex(bits), digest);
}

async function readJson(c: AppContext) {
  try {
    return (await c.req.json()) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function publicAdmin(row: Record<string, unknown>): AdminUser {
  return {
    id: String(row.id),
    username: String(row.username),
    role: String(row.role || "admin"),
    enabled: Number(row.enabled || 0),
  };
}

function isHttps(url: string): boolean {
  return new URL(url).protocol === "https:";
}

function adminSessionTtl(env: Bindings): number {
  const days = Number.parseInt(String(env.ADMIN_SESSION_DAYS || "7"), 10);
  return Math.max(1, Number.isFinite(days) ? days : 7) * 24 * 60 * 60;
}

async function currentAdmin(c: AppContext) {
  const token = getCookie(c, ADMIN_COOKIE) || "";
  if (!token) return null;
  const tokenHash = await hashSessionToken(token, c.env.SESSION_SECRET || "");
  const row = await c.env.DB.prepare(
    `SELECT s.id AS session_id, s.expires_at, s.revoked_at,
            u.id, u.username, u.role, u.enabled, u.current_session_id
       FROM admin_sessions s
       JOIN admin_users u ON u.id = s.user_id
      WHERE s.session_token_hash = ?`,
  )
    .bind(tokenHash)
    .first<Record<string, unknown>>();
  const now = nowSeconds();
  if (!row || Number(row.revoked_at || 0) || Number(row.expires_at || 0) < now) return null;
  if (!Number(row.enabled || 0) || String(row.current_session_id || "") !== String(row.session_id)) return null;
  await c.env.DB.prepare("UPDATE admin_sessions SET last_seen_at = ? WHERE id = ?")
    .bind(now, String(row.session_id))
    .run();
  return publicAdmin(row);
}

async function requireAdmin(c: AppContext) {
  const admin = await currentAdmin(c);
  if (!admin) return null;
  c.set("adminUser", admin);
  return admin;
}

async function createAppSession(
  env: Bindings,
  userId: string,
  machineId: string,
  productId: string,
  appVersion: string,
): Promise<string> {
  const old = await env.DB.prepare("SELECT current_session_id FROM app_users WHERE id = ?")
    .bind(userId)
    .first<{ current_session_id: string | null }>();
  const now = nowSeconds();
  if (old?.current_session_id) {
    await env.DB.prepare("UPDATE app_sessions SET revoked_at = ? WHERE id = ?")
      .bind(now, old.current_session_id)
      .run();
  }
  const sessionId = randomId(12);
  const token = randomToken(48);
  const tokenHash = await hashSessionToken(token, env.SESSION_SECRET || "");
  await env.DB.prepare(
    `INSERT INTO app_sessions
       (id, session_token_hash, user_id, machine_id, product_id, app_version, created_at, last_seen_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
  )
    .bind(sessionId, tokenHash, userId, machineId, productId, appVersion, now, now)
    .run();
  await env.DB.prepare("UPDATE app_users SET current_session_id = ?, last_login_at = ? WHERE id = ?")
    .bind(sessionId, now, userId)
    .run();
  return token;
}

async function createAdminSession(c: AppContext, userId: string) {
  const old = await c.env.DB.prepare("SELECT current_session_id FROM admin_users WHERE id = ?")
    .bind(userId)
    .first<{ current_session_id: string | null }>();
  const now = nowSeconds();
  if (old?.current_session_id) {
    await c.env.DB.prepare("UPDATE admin_sessions SET revoked_at = ? WHERE id = ?")
      .bind(now, old.current_session_id)
      .run();
  }
  const sessionId = randomId(12);
  const token = randomToken(48);
  await c.env.DB.prepare(
    `INSERT INTO admin_sessions
       (id, session_token_hash, user_id, created_at, last_seen_at, expires_at)
     VALUES (?, ?, ?, ?, ?, ?)`,
  )
    .bind(sessionId, await hashSessionToken(token, c.env.SESSION_SECRET || ""), userId, now, now, now + adminSessionTtl(c.env))
    .run();
  await c.env.DB.prepare("UPDATE admin_users SET current_session_id = ?, last_login_at = ? WHERE id = ?")
    .bind(sessionId, now, userId)
    .run();
  setCookie(c, ADMIN_COOKIE, token, {
    path: "/",
    httpOnly: true,
    secure: isHttps(c.req.url),
    sameSite: "Lax",
    maxAge: adminSessionTtl(c.env),
  });
}

function validateAccountInput(username: string, password: string) {
  if (!username || username.length < 3 || username.length > 40 || !/^[a-z0-9_.@-]+$/.test(username)) {
    return fail("账号需为 3-40 位，可包含字母、数字、点、下划线、横线或邮箱符号。", "bad_username");
  }
  if (!password || password.length < 6) {
    return fail("密码至少需要 6 位。", "bad_password");
  }
  return null;
}

function csvEscape(value: unknown): string {
  const text = String(value ?? "");
  if (/[",\r\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

function csvResponse(csv: string, filename: string): Response {
  return new Response(`\ufeff${csv}`, {
    headers: {
      "content-type": "text/csv; charset=utf-8",
      "content-disposition": `attachment; filename="${filename}"`,
      "cache-control": "no-store",
    },
  });
}

export function createApp() {
  const app = new Hono<AppEnv>();

  app.get("/healthz", (c) => c.json(ok({ service: "lingyi-account-worker" })));

  app.post("/api/v1/account/register", async (c) => {
    const body = await readJson(c);
    const username = normalizeUsername(body.username);
    const password = String(body.password || "");
    const redeemCode = normalizeRedeemCode(body.redeem_code);
    const machineId = String(body.machine_id || "").trim();
    const productId = String(body.product_id || "").trim();
    const appVersion = String(body.app_version || "").trim();
    const validation = validateAccountInput(username, password);
    if (validation) return c.json(validation, 400);
    if (!redeemCode) return c.json(fail("请输入兑换码。", "invalid_code"), 400);
    if (!machineId || !productId) return c.json(fail("设备信息缺失，请重试。", "bad_request"), 400);

    const existing = await c.env.DB.prepare("SELECT id FROM app_users WHERE username = ?").bind(username).first();
    if (existing) return c.json(fail("账号已存在，请直接登录。", "duplicate_user"), 409);

    const codeHash = await hashRedeemCode(redeemCode, c.env.LINGYI_CODE_HASH_PEPPER || "");
    const code = await c.env.DB.prepare("SELECT * FROM redeem_codes WHERE code_hash = ?").bind(codeHash).first<Record<string, unknown>>();
    if (!code || Number(code.disabled_at || 0)) return c.json(fail("兑换码无效或已作废。", "invalid_code"), 400);
    if (Number(code.redeemed_at || 0) || code.account_user_id) return c.json(fail("兑换码已被使用。", "code_used"), 409);

    const userId = randomId(12);
    const now = nowSeconds();
    try {
      await c.env.DB.prepare(
        "INSERT INTO app_users (id, username, password_hash, enabled, created_at, redeem_code_id) VALUES (?, ?, ?, 1, ?, ?)",
      )
        .bind(userId, username, await hashPassword(password), now, String(code.id))
        .run();
    } catch {
      return c.json(fail("账号已存在，请直接登录。", "duplicate_user"), 409);
    }

    const update = await c.env.DB.prepare(
      `UPDATE redeem_codes
          SET redeemed_at = ?, account_user_id = ?, machine_id = ?, product_id = ?
        WHERE id = ? AND redeemed_at IS NULL AND account_user_id IS NULL AND disabled_at IS NULL`,
    )
      .bind(now, userId, machineId, productId, String(code.id))
      .run();
    if (!Number(update.meta.changes || 0)) {
      await c.env.DB.prepare("DELETE FROM app_users WHERE id = ?").bind(userId).run();
      return c.json(fail("兑换码已被使用。", "code_used"), 409);
    }

    const sessionToken = await createAppSession(c.env, userId, machineId, productId, appVersion);
    return c.json(ok({ message: "注册成功，已登录。", session_token: sessionToken, username }));
  });

  app.post("/api/v1/account/login", async (c) => {
    const body = await readJson(c);
    const username = normalizeUsername(body.username);
    const password = String(body.password || "");
    const machineId = String(body.machine_id || "").trim();
    const productId = String(body.product_id || "").trim();
    const appVersion = String(body.app_version || "").trim();
    if (!username || !password || !machineId || !productId) {
      return c.json(fail("账号或密码错误。", "bad_credentials"), 400);
    }
    const user = await c.env.DB.prepare("SELECT * FROM app_users WHERE username = ?")
      .bind(username)
      .first<AppUserRow>();
    if (!user || !(await verifyPassword(password, user.password_hash))) {
      return c.json(fail("账号或密码错误。", "bad_credentials"), 401);
    }
    if (!Number(user.enabled || 0)) return c.json(fail("账号已被禁用，请联系管理员。", "account_disabled"), 403);
    const sessionToken = await createAppSession(c.env, user.id, machineId, productId, appVersion);
    return c.json(ok({ message: "登录成功。", session_token: sessionToken, username }));
  });

  app.post("/api/v1/account/session/verify", async (c) => {
    const body = await readJson(c);
    const token = String(body.session_token || "").trim();
    const machineId = String(body.machine_id || "").trim();
    const productId = String(body.product_id || "").trim();
    if (!token) return c.json(fail("请先登录账号。", "not_logged_in"), 401);
    const tokenHash = await hashSessionToken(token, c.env.SESSION_SECRET || "");
    const row = await c.env.DB.prepare(
      `SELECT s.*, u.username, u.enabled, u.current_session_id
         FROM app_sessions s
         JOIN app_users u ON u.id = s.user_id
        WHERE s.session_token_hash = ?`,
    )
      .bind(tokenHash)
      .first<Record<string, unknown>>();
    if (!row) return c.json(fail("登录状态已失效，请重新登录。", "session_revoked"), 401);
    if (Number(row.revoked_at || 0) || String(row.current_session_id || "") !== String(row.id)) {
      return c.json(fail("账号已在其他设备登录，请重新登录。", "session_revoked"), 401);
    }
    if (!Number(row.enabled || 0)) return c.json(fail("账号已被禁用，请联系管理员。", "account_disabled"), 403);
    if (String(row.machine_id || "") !== machineId) {
      return c.json(fail("当前设备与登录设备不一致，请重新登录。", "machine_mismatch"), 403);
    }
    if (String(row.product_id || "") !== productId) {
      return c.json(fail("产品版本不匹配，请重新登录。", "product_mismatch"), 403);
    }
    await c.env.DB.prepare("UPDATE app_sessions SET last_seen_at = ? WHERE id = ?").bind(nowSeconds(), String(row.id)).run();
    return c.json(ok({ message: "账号状态正常。", username: String(row.username || "") }));
  });

  app.post("/api/v1/account/logout", async (c) => {
    const body = await readJson(c);
    const token = String(body.session_token || "").trim();
    if (token) {
      const tokenHash = await hashSessionToken(token, c.env.SESSION_SECRET || "");
      const row = await c.env.DB.prepare("SELECT * FROM app_sessions WHERE session_token_hash = ?")
        .bind(tokenHash)
        .first<Record<string, unknown>>();
      if (row) {
        await c.env.DB.prepare("UPDATE app_sessions SET revoked_at = ? WHERE id = ?").bind(nowSeconds(), String(row.id)).run();
        await c.env.DB.prepare("UPDATE app_users SET current_session_id = NULL WHERE current_session_id = ?")
          .bind(String(row.id))
          .run();
      }
    }
    return c.json(ok({ message: "已退出登录。" }));
  });

  app.post("/admin/api/register", async (c) => {
    const body = await readJson(c);
    const username = normalizeUsername(body.username);
    const password = String(body.password || "");
    const validation = validateAccountInput(username, password);
    if (validation) return c.json(validation, 400);
    const count = await c.env.DB.prepare("SELECT COUNT(*) AS count FROM admin_users").first<{ count: number }>();
    const firstAdmin = Number(count?.count || 0) === 0;
    try {
      await c.env.DB.prepare(
        "INSERT INTO admin_users (id, username, password_hash, role, enabled, created_at) VALUES (?, ?, ?, 'admin', ?, ?)",
      )
        .bind(randomId(12), username, await hashPassword(password), firstAdmin ? 1 : 0, nowSeconds())
        .run();
    } catch {
      return c.json(fail("后台账号已存在。", "duplicate_user"), 409);
    }
    return c.json(
      ok({
        message: firstAdmin ? "管理员注册成功，请登录。" : "注册成功，等待管理员启用后可登录。",
        enabled: firstAdmin,
      }),
    );
  });

  app.post("/admin/api/login", async (c) => {
    const body = await readJson(c);
    const username = normalizeUsername(body.username);
    const password = String(body.password || "");
    const row = await c.env.DB.prepare("SELECT * FROM admin_users WHERE username = ?")
      .bind(username)
      .first<Record<string, unknown>>();
    if (!row || !(await verifyPassword(password, String(row.password_hash || "")))) {
      return c.json(fail("账号或密码错误。", "bad_credentials"), 401);
    }
    if (!Number(row.enabled || 0)) return c.json(fail("账号等待启用，请联系管理员。", "account_disabled"), 403);
    await createAdminSession(c, String(row.id));
    return c.json(ok({ message: "登录成功。", user: publicAdmin(row) }));
  });

  app.post("/admin/api/logout", async (c) => {
    const token = getCookie(c, ADMIN_COOKIE) || "";
    if (token) {
      const tokenHash = await hashSessionToken(token, c.env.SESSION_SECRET || "");
      const row = await c.env.DB.prepare("SELECT * FROM admin_sessions WHERE session_token_hash = ?")
        .bind(tokenHash)
        .first<Record<string, unknown>>();
      if (row) {
        await c.env.DB.prepare("UPDATE admin_sessions SET revoked_at = ? WHERE id = ?").bind(nowSeconds(), String(row.id)).run();
        await c.env.DB.prepare("UPDATE admin_users SET current_session_id = NULL WHERE current_session_id = ?")
          .bind(String(row.id))
          .run();
      }
    }
    deleteCookie(c, ADMIN_COOKIE, { path: "/" });
    return c.json(ok({ message: "已退出登录。" }));
  });

  app.get("/admin/api/me", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    return c.json(ok({ user: admin }));
  });

  app.get("/admin/api/users", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const { results } = await c.env.DB.prepare(
      `SELECT u.id, u.username, u.role, u.enabled, u.created_at, u.last_login_at,
              CASE WHEN s.id IS NOT NULL AND s.revoked_at IS NULL AND u.current_session_id = s.id THEN 1 ELSE 0 END AS online
         FROM admin_users u
         LEFT JOIN admin_sessions s ON s.id = u.current_session_id
        ORDER BY u.created_at DESC`,
    ).all();
    return c.json(ok({ users: results || [] }));
  });

  app.post("/admin/api/users/:id/enable", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    await c.env.DB.prepare("UPDATE admin_users SET enabled = 1 WHERE id = ?").bind(c.req.param("id")).run();
    return c.json(ok({ message: "后台账号已启用。" }));
  });

  app.get("/admin/api/app-users", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const { results } = await c.env.DB.prepare(
      `SELECT u.id, u.username, u.enabled, u.created_at, u.last_login_at, u.redeem_code_id,
              s.machine_id, s.product_id, s.last_seen_at,
              CASE WHEN s.id IS NOT NULL AND s.revoked_at IS NULL AND u.current_session_id = s.id THEN 1 ELSE 0 END AS online
         FROM app_users u
         LEFT JOIN app_sessions s ON s.id = u.current_session_id
        ORDER BY u.created_at DESC`,
    ).all();
    return c.json(ok({ users: results || [] }));
  });

  app.post("/admin/api/app-users/:id/enable", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    await c.env.DB.prepare("UPDATE app_users SET enabled = 1 WHERE id = ?").bind(c.req.param("id")).run();
    return c.json(ok({ message: "用户已启用。" }));
  });

  app.post("/admin/api/app-users/:id/disable", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const userId = c.req.param("id");
    await c.env.DB.prepare("UPDATE app_users SET enabled = 0, current_session_id = NULL WHERE id = ?").bind(userId).run();
    await c.env.DB.prepare("UPDATE app_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL")
      .bind(nowSeconds(), userId)
      .run();
    return c.json(ok({ message: "用户已禁用。" }));
  });

  app.post("/admin/api/codes/generate", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const body = await readJson(c);
    const count = Number.parseInt(String(body.count || "0"), 10);
    if (!Number.isFinite(count) || count < 1 || count > MAX_CODE_COUNT) {
      return c.json(fail(`生成数量需在 1-${MAX_CODE_COUNT} 之间。`, "bad_count"), 400);
    }
    const prefix = normalizePrefix(body.prefix);
    const note = String(body.note || "").trim().slice(0, 200);
    const batchId = randomId(8);
    const createdAt = nowSeconds();
    await c.env.DB.prepare(
      "INSERT INTO redeem_code_batches (id, prefix, requested_count, note, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
    )
      .bind(batchId, prefix, count, note, admin.username, createdAt)
      .run();

    const rows: string[][] = [["code", "batch_id", "prefix", "note", "created_at"]];
    const statements: D1PreparedStatement[] = [];
    const used = new Set<string>();
    while (used.size < count) {
      const code = generateRedeemCode(prefix);
      if (used.has(code)) continue;
      used.add(code);
      rows.push([code, batchId, prefix, note, String(createdAt)]);
      statements.push(
        c.env.DB.prepare("INSERT INTO redeem_codes (id, code_hash, batch_id, created_at) VALUES (?, ?, ?, ?)").bind(
          randomId(8),
          await hashRedeemCode(code, c.env.LINGYI_CODE_HASH_PEPPER || ""),
          batchId,
          createdAt,
        ),
      );
    }
    for (let i = 0; i < statements.length; i += 200) {
      await c.env.DB.batch(statements.slice(i, i + 200));
    }
    const csv = rows.map((row) => row.map(csvEscape).join(",")).join("\r\n") + "\r\n";
    return csvResponse(csv, `lingyi_redeem_codes_${batchId}.csv`);
  });

  app.get("/admin/api/codes", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const query = String(c.req.query("query") || "").trim();
    const status = String(c.req.query("status") || "all");
    const limit = Math.min(Math.max(Number.parseInt(String(c.req.query("limit") || "200"), 10) || 200, 1), 500);
    const clauses: string[] = [];
    const binds: unknown[] = [];
    if (query) {
      clauses.push("(c.id LIKE ? OR c.batch_id LIKE ?)");
      binds.push(`%${query}%`, `%${query}%`);
    }
    if (status === "unused") clauses.push("c.redeemed_at IS NULL AND c.disabled_at IS NULL");
    if (status === "redeemed") clauses.push("c.redeemed_at IS NOT NULL AND c.disabled_at IS NULL");
    if (status === "disabled") clauses.push("c.disabled_at IS NOT NULL");
    const where = clauses.length ? `WHERE ${clauses.join(" AND ")}` : "";
    const { results } = await c.env.DB.prepare(
      `SELECT c.id, c.batch_id, c.created_at, c.redeemed_at, c.machine_id, c.product_id,
              c.disabled_at, c.disabled_reason, u.username AS account_username
         FROM redeem_codes c
         LEFT JOIN app_users u ON u.id = c.account_user_id
        ${where}
        ORDER BY c.created_at DESC
        LIMIT ?`,
    )
      .bind(...binds, limit)
      .all();
    return c.json(ok({ codes: results || [] }));
  });

  app.get("/admin/api/batches", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const { results } = await c.env.DB.prepare(
      `SELECT b.id, b.prefix, b.requested_count, b.note, b.created_by, b.created_at,
              SUM(CASE WHEN c.redeemed_at IS NOT NULL THEN 1 ELSE 0 END) AS redeemed_count,
              SUM(CASE WHEN c.disabled_at IS NOT NULL THEN 1 ELSE 0 END) AS disabled_count
         FROM redeem_code_batches b
         LEFT JOIN redeem_codes c ON c.batch_id = b.id
        GROUP BY b.id
        ORDER BY b.created_at DESC
        LIMIT 100`,
    ).all();
    return c.json(ok({ batches: results || [] }));
  });

  app.get("/admin/api/batches/:id/download", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    return c.json(fail("Cloudflare 版本不保存原始兑换码 CSV，只能在生成时即时下载。", "csv_not_stored"), 410);
  });

  app.post("/admin/api/codes/:id/disable", async (c) => {
    const admin = await requireAdmin(c);
    if (!admin) return c.json(fail("请先登录后台。", "unauthorized"), 401);
    const body = await readJson(c);
    const reason = String(body.reason || "管理员作废").trim().slice(0, 120);
    const result = await c.env.DB.prepare(
      "UPDATE redeem_codes SET disabled_at = COALESCE(disabled_at, ?), disabled_reason = COALESCE(disabled_reason, ?) WHERE id = ?",
    )
      .bind(nowSeconds(), reason, c.req.param("id"))
      .run();
    if (!Number(result.meta.changes || 0)) return c.json(fail("兑换码不存在。", "not_found"), 404);
    return c.json(ok({ message: "兑换码已作废。" }));
  });

  app.notFound((c) => c.json(fail("接口不存在。", "not_found"), 404));
  return app;
}

const app = createApp();

export default app;
