const page = document.body.dataset.page;

function qs(id) {
  return document.getElementById(id);
}

function setMessage(id, text, ok = false) {
  const el = qs(id);
  if (!el) return;
  el.textContent = text || "";
  el.className = `message ${text ? (ok ? "ok" : "error") : ""}`;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "include",
    headers: { "content-type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : null;
  if (!res.ok || (data && data.ok === false)) {
    const message = data?.message || `请求失败：${res.status}`;
    const error = new Error(message);
    error.data = data;
    error.status = res.status;
    throw error;
  }
  return data || {};
}

function fmtTime(value) {
  const number = Number(value || 0);
  if (!number) return "-";
  return new Date(number * 1000).toLocaleString("zh-CN", { hour12: false });
}

function emptyRow(colspan, text) {
  return `<tr><td colspan="${colspan}" class="muted">${text}</td></tr>`;
}

async function handleLogin() {
  qs("loginForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    setMessage("message", "");
    try {
      await api("/admin/api/login", {
        method: "POST",
        body: JSON.stringify({
          username: qs("username").value,
          password: qs("password").value,
        }),
      });
      setMessage("message", "登录成功，正在进入后台。", true);
      location.href = "/admin";
    } catch (error) {
      setMessage("message", error.message);
    }
  });
}

async function handleRegister() {
  qs("registerForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    setMessage("message", "");
    try {
      const data = await api("/admin/api/register", {
        method: "POST",
        body: JSON.stringify({
          username: qs("username").value,
          password: qs("password").value,
        }),
      });
      setMessage("message", data.message || "注册成功。", true);
      setTimeout(() => {
        location.href = "/admin/login";
      }, 900);
    } catch (error) {
      setMessage("message", error.message);
    }
  });
}

function statusBadge(text, tone = "") {
  return `<span class="badge ${tone}">${text}</span>`;
}

async function loadMe() {
  try {
    const data = await api("/admin/api/me");
    qs("adminName").textContent = `当前账号：${data.user.username}`;
  } catch {
    location.href = "/admin/login";
  }
}

async function loadAdminUsers() {
  const data = await api("/admin/api/users");
  const rows = (data.users || []).map((user) => {
    const action = user.enabled
      ? ""
      : `<button class="ghost-btn" type="button" data-enable-admin="${user.id}">启用</button>`;
    return `<tr>
      <td>${user.username}<br><span class="muted">${fmtTime(user.created_at)}</span></td>
      <td>${user.role || "admin"}</td>
      <td>${user.enabled ? statusBadge("已启用", "green") : statusBadge("待启用")}</td>
      <td>${action}</td>
    </tr>`;
  });
  qs("adminUsersBody").innerHTML = rows.join("") || emptyRow(4, "暂无后台账号");
}

async function loadAppUsers() {
  const data = await api("/admin/api/app-users");
  const rows = (data.users || []).map((user) => {
    const action = user.enabled
      ? `<button class="danger-btn" type="button" data-disable-user="${user.id}">禁用</button>`
      : `<button class="ghost-btn" type="button" data-enable-user="${user.id}">启用</button>`;
    return `<tr>
      <td>${user.username}<br><span class="muted">${fmtTime(user.created_at)}</span></td>
      <td>${user.enabled ? statusBadge("正常", "green") : statusBadge("已禁用", "red")} ${user.online ? statusBadge("在线") : ""}</td>
      <td><span class="muted">${user.machine_id || "-"}<br>${user.product_id || ""}</span></td>
      <td>${action}</td>
    </tr>`;
  });
  qs("appUsersBody").innerHTML = rows.join("") || emptyRow(4, "暂无普通用户");
}

async function loadBatches() {
  const data = await api("/admin/api/batches");
  const rows = (data.batches || []).map((batch) => `<tr>
    <td>${batch.id}<br><span class="muted">${batch.note || ""}<br>${fmtTime(batch.created_at)}</span></td>
    <td>${batch.requested_count}</td>
    <td>${batch.redeemed_count || 0}</td>
    <td>${batch.disabled_count || 0}</td>
  </tr>`);
  qs("batchesBody").innerHTML = rows.join("") || emptyRow(4, "暂无批次");
}

function codeStatus(code) {
  if (code.disabled_at) return statusBadge("已作废", "red");
  if (code.redeemed_at) return statusBadge("已使用", "green");
  return statusBadge("未使用");
}

async function loadCodes() {
  const query = encodeURIComponent(qs("codeQuery").value || "");
  const status = encodeURIComponent(qs("codeStatus").value || "all");
  const data = await api(`/admin/api/codes?query=${query}&status=${status}`);
  const rows = (data.codes || []).map((code) => {
    const action = code.disabled_at
      ? ""
      : `<button class="danger-btn" type="button" data-disable-code="${code.id}">作废</button>`;
    return `<tr>
      <td>${code.id}<br><span class="muted">${fmtTime(code.created_at)}</span></td>
      <td>${code.batch_id || "-"}</td>
      <td>${codeStatus(code)}<br><span class="muted">${code.disabled_reason || ""}</span></td>
      <td>${code.account_username || "-"}<br><span class="muted">${code.machine_id || ""}</span></td>
      <td>${action}</td>
    </tr>`;
  });
  qs("codesBody").innerHTML = rows.join("") || emptyRow(5, "暂无兑换码记录");
}

async function refreshAll() {
  await loadMe();
  await Promise.all([loadAdminUsers(), loadAppUsers(), loadBatches(), loadCodes()]);
}

async function handleGenerate() {
  qs("generateForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    setMessage("generateMessage", "");
    const payload = {
      count: Number(qs("codeCount").value),
      prefix: qs("codePrefix").value,
      note: qs("codeNote").value,
    };
    try {
      const res = await fetch("/admin/api/codes/generate", {
        method: "POST",
        credentials: "include",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const contentType = res.headers.get("content-type") || "";
      if (!res.ok) {
        const data = contentType.includes("application/json") ? await res.json() : {};
        throw new Error(data.message || `生成失败：${res.status}`);
      }
      const blob = await res.blob();
      const disposition = res.headers.get("content-disposition") || "";
      const filename = disposition.match(/filename="([^"]+)"/)?.[1] || "lingyi_redeem_codes.txt";
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setMessage("generateMessage", `已生成 ${payload.count} 个兑换码并开始下载 TXT。`, true);
      await Promise.all([loadBatches(), loadCodes()]);
    } catch (error) {
      setMessage("generateMessage", error.message);
    }
  });
}

async function handleDashboardClicks() {
  document.addEventListener("click", async (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    try {
      const adminId = target.dataset.enableAdmin;
      if (adminId) {
        await api(`/admin/api/users/${adminId}/enable`, { method: "POST" });
        await loadAdminUsers();
      }
      const enableUser = target.dataset.enableUser;
      if (enableUser) {
        await api(`/admin/api/app-users/${enableUser}/enable`, { method: "POST" });
        await loadAppUsers();
      }
      const disableUser = target.dataset.disableUser;
      if (disableUser && confirm("确认禁用这个用户账号？")) {
        await api(`/admin/api/app-users/${disableUser}/disable`, { method: "POST" });
        await loadAppUsers();
      }
      const disableCode = target.dataset.disableCode;
      if (disableCode) {
        const reason = prompt("作废原因", "管理员作废");
        if (reason !== null) {
          await api(`/admin/api/codes/${disableCode}/disable`, {
            method: "POST",
            body: JSON.stringify({ reason }),
          });
          await Promise.all([loadCodes(), loadBatches()]);
        }
      }
    } catch (error) {
      alert(error.message);
    }
  });
}

async function handleDashboard() {
  qs("refreshAll").addEventListener("click", refreshAll);
  qs("loadCodesBtn").addEventListener("click", loadCodes);
  qs("logoutBtn").addEventListener("click", async () => {
    await api("/admin/api/logout", { method: "POST" }).catch(() => {});
    location.href = "/admin/login";
  });
  await handleGenerate();
  await handleDashboardClicks();
  await refreshAll();
}

if (page === "login") handleLogin();
if (page === "register") handleRegister();
if (page === "dashboard") handleDashboard();
