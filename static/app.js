const state = {
  token: localStorage.getItem("dompetku_token") || "",
  user: null,
  currentView: "dashboard",
  currentMonth: new Date().toISOString().slice(0, 7),
  wallets: [],
  categories: [],
  transactions: [],
  budgets: [],
  goals: [],
  roles: [],
  permissions: [],
  users: [],
  auditLogs: [],
  budgetTab: "budgets",
  rbacTab: "matrix",
};

const VIEW_META = {
  dashboard: ["Dashboard Keuangan", "Ringkasan saldo, arus kas, dan target tabungan Anda"],
  transactions: ["Transaksi Keuangan", "Kelola catatan pemasukan dan pengeluaran secara real-time"],
  wallets: ["Dompet & Rekening", "Kelola rekening bank, dompet tunai, e-wallet, dan investasi"],
  budgets: ["Kategori & Anggaran", "Atur kategori dan batas pengeluaran bulanan"],
  goals: ["Target Tabungan", "Pantau dan setor dana menuju target finansial Anda"],
  reports: ["Laporan & Ekspor", "Analisis ringkasan keuangan bulanan dan unduh laporan CSV"],
  rbac: ["Pengguna & RBAC", "Kelola Role, Matriks Izin Akses (RBAC), dan akun pengguna"],
  audit: ["Audit Log Aktivitas", "Rekam jejak autentikasi, CRUD data, dan perubahan RBAC"],
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatRp(num) {
  const value = Number(num || 0);
  return "Rp " + value.toLocaleString("id-ID", { maximumFractionDigits: 0 });
}

function hasPerm(code) {
  return Boolean(state.user && Array.isArray(state.user.permissions) && state.user.permissions.includes(code));
}

function hasAnyPerm(codes) {
  return codes.some((c) => hasPerm(c));
}

function roleBadgeClass(roleName) {
  if (roleName === "admin") return "badge-admin";
  if (roleName === "member") return "badge-member";
  if (roleName === "auditor") return "badge-auditor";
  return "badge-custom";
}

function showToast(message, type = "success") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3600);
}

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, { ...options, headers });
  if (res.status === 401 && state.token && !path.startsWith("/api/auth/login")) {
    logout(true);
    throw new Error("Sesi berakhir, silakan masuk kembali.");
  }
  if (!res.ok) {
    let msg = `Terjadi kesalahan (${res.status})`;
    try {
      const data = await res.json();
      if (data.detail) msg = data.detail;
    } catch (_) {}
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res.text();
}

function openModal(title, htmlContent) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = htmlContent;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
  document.getElementById("modal-body").innerHTML = "";
}

// ---------------------------------------------------------------------------
// AUTH & NAVIGATION
// ---------------------------------------------------------------------------

function showAuthScreen() {
  document.getElementById("auth-screen").classList.remove("hidden");
  document.getElementById("app-shell").classList.add("hidden");
}

function showAppShell() {
  document.getElementById("auth-screen").classList.add("hidden");
  document.getElementById("app-shell").classList.remove("hidden");
  renderUserChrome();
  applySidebarRBAC();
  navigate(state.currentView);
}

function renderUserChrome() {
  const u = state.user;
  document.getElementById("user-avatar").textContent = (u.full_name || "U").charAt(0).toUpperCase();
  document.getElementById("sidebar-user-name").textContent = u.full_name;
  const roleBadge = document.getElementById("sidebar-user-role");
  roleBadge.textContent = u.role_display_name;
  roleBadge.className = `badge ${roleBadgeClass(u.role_name)}`;

  document.getElementById("topbar-role-label").textContent = u.role_display_name;
  document.getElementById("topbar-perm-count").textContent = String((u.permissions || []).length);

  const canWriteAnything = hasAnyPerm([
    "transactions.create", "wallets.create", "budgets.create", "goals.create", "rbac.manage", "users.manage"
  ]);
  const roBanner = document.getElementById("readonly-banner");
  if (!canWriteAnything) {
    document.getElementById("readonly-role-name").textContent = u.role_display_name;
    roBanner.classList.remove("hidden");
  } else {
    roBanner.classList.add("hidden");
  }
}

function applySidebarRBAC() {
  document.querySelectorAll("#sidebar-nav [data-perm]").forEach((el) => {
    const p = el.getAttribute("data-perm");
    el.classList.toggle("hidden", !hasPerm(p));
  });
  document.querySelectorAll("#sidebar-nav [data-any-perm]").forEach((el) => {
    const list = el.getAttribute("data-any-perm").split(",");
    el.classList.toggle("hidden", !hasAnyPerm(list));
  });
}

function logout(silent = false) {
  state.token = "";
  state.user = null;
  state.currentView = "dashboard";
  localStorage.removeItem("dompetku_token");
  showAuthScreen();
  if (!silent) showToast("Anda telah keluar dari aplikasi.");
}

async function bootstrapSession() {
  if (!state.token) {
    showAuthScreen();
    return;
  }
  try {
    state.user = await apiFetch("/api/auth/me");
    showAppShell();
  } catch (err) {
    logout(true);
  }
}

async function navigate(view) {
  state.currentView = view;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === view);
  });
  const [title, sub] = VIEW_META[view] || ["DompetKu", ""];
  document.getElementById("view-title").textContent = title;
  document.getElementById("view-subtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");

  const main = document.getElementById("main-content");
  main.innerHTML = `<div class="card"><p class="muted">Memuat data...</p></div>`;

  try {
    if (view === "dashboard") await renderDashboard();
    else if (view === "transactions") await renderTransactions();
    else if (view === "wallets") await renderWallets();
    else if (view === "budgets") await renderBudgetsAndCategories();
    else if (view === "goals") await renderGoals();
    else if (view === "reports") await renderReports();
    else if (view === "rbac") await renderRbacAndUsers();
    else if (view === "audit") await renderAuditLogs();
  } catch (err) {
    main.innerHTML = `<div class="card"><h3>Gagal Memuat Halaman</h3><p class="muted">${escapeHtml(err.message)}</p></div>`;
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// DASHBOARD
// ---------------------------------------------------------------------------

function buildMonthlyBarSvg(series) {
  if (!series || series.length === 0) {
    return `<p class="muted">Belum ada data transaksi untuk grafik.</p>`;
  }
  const width = 560;
  const height = 220;
  const padL = 55;
  const padR = 20;
  const padT = 20;
  const padB = 34;
  const maxVal = Math.max(...series.flatMap((s) => [s.income, s.expense]), 100000);
  const chartW = width - padL - padR;
  const chartH = height - padT - padB;
  const groupW = chartW / series.length;
  const barW = Math.min(28, (groupW - 18) / 2);

  let bars = "";
  series.forEach((s, idx) => {
    const cx = padL + idx * groupW + groupW / 2;
    const hIn = (s.income / maxVal) * chartH;
    const hEx = (s.expense / maxVal) * chartH;
    const yIn = padT + chartH - hIn;
    const yEx = padT + chartH - hEx;
    bars += `
      <rect x="${cx - barW - 3}" y="${yIn}" width="${barW}" height="${hIn}" rx="4" fill="#10b981">
        <title>Pemasukan ${escapeHtml(s.month)}: ${formatRp(s.income)}</title>
      </rect>
      <rect x="${cx + 3}" y="${yEx}" width="${barW}" height="${hEx}" rx="4" fill="#ef4444">
        <title>Pengeluaran ${escapeHtml(s.month)}: ${formatRp(s.expense)}</title>
      </rect>
      <text x="${cx}" y="${height - 10}" text-anchor="middle" font-size="11" fill="#64748b">${escapeHtml(s.month)}</text>
    `;
  });

  const midLabel = formatRp(maxVal / 2).replace("Rp ", "");
  const topLabel = formatRp(maxVal).replace("Rp ", "");
  return `
    <svg viewBox="0 0 ${width} ${height}" class="chart-svg">
      <line x1="${padL}" y1="${padT}" x2="${width - padR}" y2="${padT}" stroke="#e2e8f0" stroke-dasharray="3 3"/>
      <line x1="${padL}" y1="${padT + chartH / 2}" x2="${width - padR}" y2="${padT + chartH / 2}" stroke="#e2e8f0" stroke-dasharray="3 3"/>
      <line x1="${padL}" y1="${padT + chartH}" x2="${width - padR}" y2="${padT + chartH}" stroke="#cbd5e1"/>
      <text x="${padL - 6}" y="${padT + 4}" text-anchor="end" font-size="10" fill="#64748b">${escapeHtml(topLabel)}</text>
      <text x="${padL - 6}" y="${padT + chartH / 2 + 4}" text-anchor="end" font-size="10" fill="#64748b">${escapeHtml(midLabel)}</text>
      <text x="${padL - 6}" y="${padT + chartH + 4}" text-anchor="end" font-size="10" fill="#64748b">0</text>
      ${bars}
    </svg>
    <div style="display:flex;gap:16px;font-size:0.82rem;margin-top:8px;">
      <span><span style="display:inline-block;width:10px;height:10px;background:#10b981;border-radius:2px;"></span> Pemasukan</span>
      <span><span style="display:inline-block;width:10px;height:10px;background:#ef4444;border-radius:2px;"></span> Pengeluaran</span>
    </div>
  `;
}

async function renderDashboard() {
  const data = await apiFetch(`/api/dashboard?month=${encodeURIComponent(state.currentMonth)}`);
  const main = document.getElementById("main-content");

  const totalExpCat = data.expense_by_category.reduce((acc, c) => acc + c.total, 0) || 1;
  const catBreakdownHtml = data.expense_by_category.length
    ? data.expense_by_category
        .map((c) => {
          const pct = Math.round((c.total / totalExpCat) * 100);
          return `
            <div class="breakdown-row">
              <div class="breakdown-top">
                <span>${escapeHtml(c.name)}</span>
                <span>${formatRp(c.total)} (${pct}%)</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill" style="width:${pct}%;background:${escapeHtml(c.color)}"></div>
              </div>
            </div>`;
        })
        .join("")
    : `<p class="muted">Belum ada pengeluaran pada bulan ${escapeHtml(data.month)}.</p>`;

  const recentRows = data.recent_transactions.length
    ? data.recent_transactions
        .map(
          (t) => `
          <tr>
            <td>${escapeHtml(t.tx_date)}</td>
            <td><strong>${escapeHtml(t.description)}</strong><br><small class="muted">${escapeHtml(t.wallet_name)}</small></td>
            <td><span class="badge badge-custom">${escapeHtml(t.category_name)}</span></td>
            <td class="text-right ${t.tx_type === "income" ? "text-income" : "text-expense"}">
              ${t.tx_type === "income" ? "+" : "-"} ${formatRp(t.amount)}
            </td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="muted">Belum ada transaksi tercatat.</td></tr>`;

  const walletsMini = data.wallets
    .map(
      (w) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--border);">
        <div>
          <strong>${escapeHtml(w.name)}</strong>
          <div class="muted" style="font-size:0.78rem;">${escapeHtml(w.wallet_type.toUpperCase())} ${w.account_number ? "• " + escapeHtml(w.account_number) : ""}</div>
        </div>
        <strong>${formatRp(w.balance)}</strong>
      </div>`
    )
    .join("");

  main.innerHTML = `
    <div class="toolbar">
      <div class="filter-group">
        <label for="dash-month">Periode Bulan:</label>
        <input type="month" id="dash-month" value="${escapeHtml(state.currentMonth)}" />
      </div>
      ${
        hasPerm("transactions.create")
          ? `<button class="btn btn-primary" id="dash-add-tx-btn">+ Catat Transaksi</button>`
          : ""
      }
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Total Saldo Seluruh Dompet</div>
        <div class="kpi-value" style="color:var(--primary)">${formatRp(data.total_balance)}</div>
        <div class="kpi-sub">${data.wallets.length} rekening &amp; dompet aktif</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Pemasukan (${escapeHtml(data.month)})</div>
        <div class="kpi-value text-income">${formatRp(data.month_income)}</div>
        <div class="kpi-sub">Total dana masuk bulan ini</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Pengeluaran (${escapeHtml(data.month)})</div>
        <div class="kpi-value text-expense">${formatRp(data.month_expense)}</div>
        <div class="kpi-sub">${data.month_tx_count} transaksi tercatat</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Arus Kas Bersih</div>
        <div class="kpi-value" style="color:${data.net_cashflow >= 0 ? "var(--emerald)" : "var(--danger)"}">
          ${formatRp(data.net_cashflow)}
        </div>
        <div class="kpi-sub">${data.net_cashflow >= 0 ? "Surplus keuangan sehat" : "Defisit, periksa anggaran"}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h3>Tren Arus Kas Bulanan</h3>
        </div>
        ${buildMonthlyBarSvg(data.monthly_series)}
      </div>
      <div class="card">
        <div class="card-header">
          <h3>Pengeluaran per Kategori (${escapeHtml(data.month)})</h3>
        </div>
        <div class="breakdown-list">${catBreakdownHtml}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h3>Transaksi Terbaru</h3>
          ${hasPerm("transactions.read") ? `<button class="btn btn-outline btn-sm" id="dash-see-tx">Lihat Semua</button>` : ""}
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Tanggal</th><th>Keterangan</th><th>Kategori</th><th class="text-right">Nominal</th></tr>
            </thead>
            <tbody>${recentRows}</tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-header">
          <h3>Ringkasan Saldo Dompet</h3>
          ${hasPerm("wallets.read") ? `<button class="btn btn-outline btn-sm" id="dash-see-wallets">Kelola Dompet</button>` : ""}
        </div>
        ${walletsMini}
      </div>
    </div>
  `;

  document.getElementById("dash-month").addEventListener("change", (e) => {
    state.currentMonth = e.target.value || state.currentMonth;
    renderDashboard();
  });
  const addBtn = document.getElementById("dash-add-tx-btn");
  if (addBtn) addBtn.addEventListener("click", () => openTransactionModal());
  const seeTx = document.getElementById("dash-see-tx");
  if (seeTx) seeTx.addEventListener("click", () => navigate("transactions"));
  const seeWallets = document.getElementById("dash-see-wallets");
  if (seeWallets) seeWallets.addEventListener("click", () => navigate("wallets"));
}

// ---------------------------------------------------------------------------
// CRUD 1: TRANSACTIONS
// ---------------------------------------------------------------------------

async function ensureWalletsAndCategories() {
  const [cats, wallets] = await Promise.all([
    apiFetch("/api/categories"),
    hasPerm("wallets.read") ? apiFetch("/api/wallets") : Promise.resolve([]),
  ]);
  state.categories = cats;
  state.wallets = wallets;
}

async function renderTransactions() {
  await ensureWalletsAndCategories();
  const txType = document.getElementById("flt-tx-type")?.value || "";
  const walletId = document.getElementById("flt-tx-wallet")?.value || "";
  const search = document.getElementById("flt-tx-search")?.value || "";

  const params = new URLSearchParams();
  if (txType) params.set("tx_type", txType);
  if (walletId) params.set("wallet_id", walletId);
  if (search) params.set("search", search);

  state.transactions = await apiFetch(`/api/transactions?${params.toString()}`);

  const canCreate = hasPerm("transactions.create");
  const canUpdate = hasPerm("transactions.update");
  const canDelete = hasPerm("transactions.delete");

  const walletOpts = state.wallets
    .map((w) => `<option value="${w.id}" ${String(w.id) === walletId ? "selected" : ""}>${escapeHtml(w.name)}</option>`)
    .join("");

  const rowsHtml = state.transactions.length
    ? state.transactions
        .map(
          (t) => `
        <tr>
          <td>${escapeHtml(t.tx_date)}</td>
          <td>
            <strong>${escapeHtml(t.description)}</strong>
            ${t.notes ? `<div class="muted" style="font-size:0.78rem;">${escapeHtml(t.notes)}</div>` : ""}
          </td>
          <td><span class="badge badge-custom">${escapeHtml(t.category_name)}</span></td>
          <td>${escapeHtml(t.wallet_name)}</td>
          <td><span class="badge ${t.tx_type === "income" ? "badge-income" : "badge-expense"}">${t.tx_type === "income" ? "Pemasukan" : "Pengeluaran"}</span></td>
          <td class="text-right ${t.tx_type === "income" ? "text-income" : "text-expense"}">${formatRp(t.amount)}</td>
          ${
            canUpdate || canDelete
              ? `<td class="actions-cell">
                  ${canUpdate ? `<button class="btn btn-outline btn-sm" onclick="openTransactionModal(${t.id})">Edit</button>` : ""}
                  ${canDelete ? `<button class="btn btn-danger btn-sm" onclick="deleteTransaction(${t.id})">Hapus</button>` : ""}
                </td>`
              : ""
          }
        </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="muted">Tidak ada transaksi yang cocok dengan filter.</td></tr>`;

  document.getElementById("main-content").innerHTML = `
    <div class="card">
      <div class="card-header">
        <div class="filter-group">
          <input type="text" id="flt-tx-search" placeholder="Cari deskripsi/kategori..." value="${escapeHtml(search)}" />
          <select id="flt-tx-type">
            <option value="">Semua Jenis</option>
            <option value="income" ${txType === "income" ? "selected" : ""}>Pemasukan</option>
            <option value="expense" ${txType === "expense" ? "selected" : ""}>Pengeluaran</option>
          </select>
          <select id="flt-tx-wallet">
            <option value="">Semua Dompet</option>
            ${walletOpts}
          </select>
          <button class="btn btn-outline btn-sm" id="flt-tx-apply">Filter</button>
        </div>
        ${canCreate ? `<button class="btn btn-primary" id="btn-add-tx">+ Tambah Transaksi</button>` : ""}
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Tanggal</th>
              <th>Deskripsi</th>
              <th>Kategori</th>
              <th>Dompet</th>
              <th>Jenis</th>
              <th class="text-right">Nominal</th>
              ${canUpdate || canDelete ? `<th class="text-right">Aksi</th>` : ""}
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("flt-tx-apply").addEventListener("click", renderTransactions);
  const addBtn = document.getElementById("btn-add-tx");
  if (addBtn) addBtn.addEventListener("click", () => openTransactionModal());
}

async function openTransactionModal(txId = null) {
  await ensureWalletsAndCategories();
  const tx = txId ? state.transactions.find((t) => t.id === txId) : null;
  const today = new Date().toISOString().slice(0, 10);

  const walletOpts = state.wallets
    .map((w) => `<option value="${w.id}" ${tx && tx.wallet_id === w.id ? "selected" : ""}>${escapeHtml(w.name)} (${formatRp(w.balance)})</option>`)
    .join("");
  const catOpts = state.categories
    .map((c) => `<option value="${c.id}" ${tx && tx.category_id === c.id ? "selected" : ""}>[${c.type === "income" ? "Masuk" : "Keluar"}] ${escapeHtml(c.name)}</option>`)
    .join("");

  openModal(
    tx ? "Edit Transaksi Keuangan" : "Tambah Transaksi Baru",
    `
    <form id="tx-modal-form">
      <div class="form-row">
        <div class="form-group">
          <label>Jenis Transaksi</label>
          <select id="tx-type" required>
            <option value="expense" ${!tx || tx.tx_type === "expense" ? "selected" : ""}>Pengeluaran</option>
            <option value="income" ${tx && tx.tx_type === "income" ? "selected" : ""}>Pemasukan</option>
          </select>
        </div>
        <div class="form-group">
          <label>Tanggal</label>
          <input type="date" id="tx-date" required value="${tx ? escapeHtml(tx.tx_date) : today}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Dompet / Rekening</label>
          <select id="tx-wallet" required>${walletOpts}</select>
        </div>
        <div class="form-group">
          <label>Kategori</label>
          <select id="tx-category" required>${catOpts}</select>
        </div>
      </div>
      <div class="form-group">
        <label>Nominal (Rp)</label>
        <input type="number" id="tx-amount" min="1" step="any" required value="${tx ? tx.amount : ""}" placeholder="Contoh: 150000" />
      </div>
      <div class="form-group">
        <label>Deskripsi</label>
        <input type="text" id="tx-desc" required value="${tx ? escapeHtml(tx.description) : ""}" placeholder="Contoh: Makan siang atau Gaji bulanan" />
      </div>
      <div class="form-group">
        <label>Catatan (Opsional)</label>
        <textarea id="tx-notes" rows="2" placeholder="Catatan tambahan...">${tx ? escapeHtml(tx.notes || "") : ""}</textarea>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">${tx ? "Simpan Perubahan" : "Simpan Transaksi"}</button>
      </div>
    </form>
    `
  );

  document.getElementById("tx-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      tx_type: document.getElementById("tx-type").value,
      tx_date: document.getElementById("tx-date").value,
      wallet_id: Number(document.getElementById("tx-wallet").value),
      category_id: Number(document.getElementById("tx-category").value),
      amount: Number(document.getElementById("tx-amount").value),
      description: document.getElementById("tx-desc").value,
      notes: document.getElementById("tx-notes").value,
    };
    try {
      if (tx) {
        await apiFetch(`/api/transactions/${tx.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Transaksi berhasil diperbarui & saldo disesuaikan.");
      } else {
        await apiFetch("/api/transactions", { method: "POST", body: JSON.stringify(payload) });
        showToast("Transaksi berhasil dicatat & saldo dompet diperbarui.");
      }
      closeModal();
      navigate(state.currentView);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteTransaction(id) {
  if (!confirm("Hapus transaksi ini? Saldo dompet terkait akan dikembalikan otomatis.")) return;
  try {
    await apiFetch(`/api/transactions/${id}`, { method: "DELETE" });
    showToast("Transaksi berhasil dihapus.");
    renderTransactions();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// CRUD 2: WALLETS
// ---------------------------------------------------------------------------

async function renderWallets() {
  state.wallets = await apiFetch("/api/wallets");
  const canCreate = hasPerm("wallets.create");
  const canUpdate = hasPerm("wallets.update");
  const canDelete = hasPerm("wallets.delete");
  const total = state.wallets.reduce((s, w) => s + w.balance, 0);

  const cardsHtml = state.wallets
    .map(
      (w) => `
      <div class="card wallet-card" style="border-top-color:${escapeHtml(w.color)}">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <span class="badge badge-custom">${escapeHtml(w.wallet_type.toUpperCase())}</span>
            <small class="muted">${w.tx_count || 0} transaksi</small>
          </div>
          <h3>${escapeHtml(w.name)}</h3>
          <p class="muted" style="font-size:0.82rem;margin-bottom:10px;">${escapeHtml(w.account_number || "Tanpa nomor rekening")}</p>
          <div class="wallet-balance">${formatRp(w.balance)}</div>
        </div>
        ${
          canUpdate || canDelete
            ? `<div class="actions-cell" style="justify-content:flex-start;margin-top:8px;">
                ${canUpdate ? `<button class="btn btn-outline btn-sm" onclick="openWalletModal(${w.id})">Edit</button>` : ""}
                ${canDelete ? `<button class="btn btn-danger btn-sm" onclick="deleteWallet(${w.id})">Hapus</button>` : ""}
              </div>`
            : ""
        }
      </div>`
    )
    .join("");

  document.getElementById("main-content").innerHTML = `
    <div class="toolbar">
      <div>
        <h3>Total Kekayaan Likuid: <span style="color:var(--primary)">${formatRp(total)}</span></h3>
      </div>
      ${canCreate ? `<button class="btn btn-primary" id="btn-add-wallet">+ Tambah Dompet</button>` : ""}
    </div>
    <div class="grid-cards">${cardsHtml}</div>
  `;

  const addBtn = document.getElementById("btn-add-wallet");
  if (addBtn) addBtn.addEventListener("click", () => openWalletModal());
}

function openWalletModal(walletId = null) {
  const w = walletId ? state.wallets.find((x) => x.id === walletId) : null;
  openModal(
    w ? "Edit Dompet / Rekening" : "Tambah Dompet / Rekening",
    `
    <form id="wallet-modal-form">
      <div class="form-group">
        <label>Nama Dompet / Rekening</label>
        <input type="text" id="w-name" required value="${w ? escapeHtml(w.name) : ""}" placeholder="Contoh: Bank BRI atau OVO" />
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Jenis</label>
          <select id="w-type">
            <option value="bank" ${w && w.wallet_type === "bank" ? "selected" : ""}>Rekening Bank</option>
            <option value="cash" ${w && w.wallet_type === "cash" ? "selected" : ""}>Tunai / Cash</option>
            <option value="ewallet" ${w && w.wallet_type === "ewallet" ? "selected" : ""}>E-Wallet</option>
            <option value="investment" ${w && w.wallet_type === "investment" ? "selected" : ""}>Investasi / Tabungan</option>
          </select>
        </div>
        <div class="form-group">
          <label>Warna Kartu</label>
          <input type="color" id="w-color" value="${w ? escapeHtml(w.color) : "#2563eb"}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Nomor Rekening / Keterangan</label>
          <input type="text" id="w-acc" value="${w ? escapeHtml(w.account_number || "") : ""}" placeholder="Opsional" />
        </div>
        <div class="form-group">
          <label>Saldo (Rp)</label>
          <input type="number" id="w-bal" min="0" step="any" required value="${w ? w.balance : 0}" />
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Dompet</button>
      </div>
    </form>
    `
  );

  document.getElementById("wallet-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("w-name").value,
      wallet_type: document.getElementById("w-type").value,
      color: document.getElementById("w-color").value,
      account_number: document.getElementById("w-acc").value,
      balance: Number(document.getElementById("w-bal").value),
    };
    try {
      if (w) {
        await apiFetch(`/api/wallets/${w.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Dompet berhasil diperbarui.");
      } else {
        await apiFetch("/api/wallets", { method: "POST", body: JSON.stringify(payload) });
        showToast("Dompet baru berhasil ditambahkan.");
      }
      closeModal();
      renderWallets();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteWallet(id) {
  if (!confirm("Yakin ingin menghapus dompet ini?")) return;
  try {
    await apiFetch(`/api/wallets/${id}`, { method: "DELETE" });
    showToast("Dompet berhasil dihapus.");
    renderWallets();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// CRUD 3: CATEGORIES & BUDGETS
// ---------------------------------------------------------------------------

async function renderBudgetsAndCategories() {
  const [budgets, cats] = await Promise.all([
    apiFetch(`/api/budgets?month=${encodeURIComponent(state.currentMonth)}`),
    apiFetch("/api/categories"),
  ]);
  state.budgets = budgets;
  state.categories = cats;

  const canCreate = hasPerm("budgets.create");
  const canUpdate = hasPerm("budgets.update");
  const canDelete = hasPerm("budgets.delete");

  const budgetsHtml = budgets.length
    ? budgets
        .map((b) => {
          const pct = Math.min(100, b.percent_used);
          const barColor = b.percent_used >= 100 ? "#dc2626" : b.percent_used >= 80 ? "#d97706" : "#10b981";
          return `
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong>${escapeHtml(b.category_name)}</strong>
                <span class="badge ${b.percent_used >= 100 ? "badge-expense" : "badge-active"}">${b.percent_used}% terpakai</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill" style="width:${pct}%;background:${barColor}"></div>
              </div>
              <div style="display:flex;justify-content:space-between;font-size:0.86rem;margin-bottom:8px;">
                <span>Terpakai: <strong>${formatRp(b.spent_amount)}</strong></span>
                <span>Batas: <strong>${formatRp(b.limit_amount)}</strong></span>
              </div>
              <p class="muted" style="font-size:0.8rem;">Sisa: ${formatRp(b.remaining)} ${b.notes ? "• " + escapeHtml(b.notes) : ""}</p>
              ${
                canUpdate || canDelete
                  ? `<div class="actions-cell" style="justify-content:flex-start;margin-top:12px;">
                      ${canUpdate ? `<button class="btn btn-outline btn-sm" onclick="openBudgetModal(${b.id})">Edit</button>` : ""}
                      ${canDelete ? `<button class="btn btn-danger btn-sm" onclick="deleteBudget(${b.id})">Hapus</button>` : ""}
                    </div>`
                  : ""
              }
            </div>`;
        })
        .join("")
    : `<div class="card"><p class="muted">Belum ada anggaran ditetapkan untuk bulan ${escapeHtml(state.currentMonth)}.</p></div>`;

  const catRows = cats
    .map(
      (c) => `
      <tr>
        <td><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:${escapeHtml(c.color)};margin-right:8px;"></span><strong>${escapeHtml(c.name)}</strong></td>
        <td><span class="badge ${c.type === "income" ? "badge-income" : "badge-expense"}">${c.type === "income" ? "Pemasukan" : "Pengeluaran"}</span></td>
        <td>${c.tx_count || 0} transaksi</td>
        ${
          canUpdate || canDelete
            ? `<td class="actions-cell">
                ${canUpdate ? `<button class="btn btn-outline btn-sm" onclick="openCategoryModal(${c.id})">Edit</button>` : ""}
                ${canDelete ? `<button class="btn btn-danger btn-sm" onclick="deleteCategory(${c.id})">Hapus</button>` : ""}
              </td>`
            : ""
        }
      </tr>`
    )
    .join("");

  document.getElementById("main-content").innerHTML = `
    <div class="tabs-bar">
      <button class="tab-btn ${state.budgetTab === "budgets" ? "active" : ""}" id="tab-budgets">Anggaran Bulanan</button>
      <button class="tab-btn ${state.budgetTab === "categories" ? "active" : ""}" id="tab-categories">Kelola Kategori (${cats.length})</button>
    </div>

    <div id="panel-budgets" class="${state.budgetTab === "budgets" ? "" : "hidden"}">
      <div class="toolbar" style="margin-bottom:16px;">
        <div class="filter-group">
          <label>Bulan Anggaran:</label>
          <input type="month" id="budget-month" value="${escapeHtml(state.currentMonth)}" />
        </div>
        ${canCreate ? `<button class="btn btn-primary" id="btn-add-budget">+ Tambah Anggaran</button>` : ""}
      </div>
      <div class="grid-cards">${budgetsHtml}</div>
    </div>

    <div id="panel-categories" class="${state.budgetTab === "categories" ? "" : "hidden"}">
      <div class="card">
        <div class="card-header">
          <h3>Daftar Kategori Transaksi</h3>
          ${canCreate ? `<button class="btn btn-primary" id="btn-add-cat">+ Tambah Kategori</button>` : ""}
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Nama Kategori</th><th>Jenis</th><th>Penggunaan</th>${canUpdate || canDelete ? `<th class="text-right">Aksi</th>` : ""}</tr>
            </thead>
            <tbody>${catRows}</tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  document.getElementById("tab-budgets").addEventListener("click", () => {
    state.budgetTab = "budgets";
    renderBudgetsAndCategories();
  });
  document.getElementById("tab-categories").addEventListener("click", () => {
    state.budgetTab = "categories";
    renderBudgetsAndCategories();
  });
  document.getElementById("budget-month").addEventListener("change", (e) => {
    state.currentMonth = e.target.value || state.currentMonth;
    renderBudgetsAndCategories();
  });
  const addB = document.getElementById("btn-add-budget");
  if (addB) addB.addEventListener("click", () => openBudgetModal());
  const addC = document.getElementById("btn-add-cat");
  if (addC) addC.addEventListener("click", () => openCategoryModal());
}

function openBudgetModal(budgetId = null) {
  const b = budgetId ? state.budgets.find((x) => x.id === budgetId) : null;
  const expenseCats = state.categories.filter((c) => c.type === "expense");
  const catOpts = expenseCats
    .map((c) => `<option value="${c.id}" ${b && b.category_id === c.id ? "selected" : ""}>${escapeHtml(c.name)}</option>`)
    .join("");

  openModal(
    b ? "Edit Anggaran Bulanan" : "Tambah Anggaran Bulanan",
    `
    <form id="budget-modal-form">
      <div class="form-group">
        <label>Kategori Pengeluaran</label>
        <select id="b-cat" required>${catOpts}</select>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Bulan</label>
          <input type="month" id="b-month" required value="${b ? escapeHtml(b.month) : escapeHtml(state.currentMonth)}" />
        </div>
        <div class="form-group">
          <label>Batas Anggaran (Rp)</label>
          <input type="number" id="b-limit" min="1000" step="any" required value="${b ? b.limit_amount : ""}" placeholder="Contoh: 1500000" />
        </div>
      </div>
      <div class="form-group">
        <label>Catatan</label>
        <input type="text" id="b-notes" value="${b ? escapeHtml(b.notes || "") : ""}" placeholder="Opsional" />
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Anggaran</button>
      </div>
    </form>
    `
  );

  document.getElementById("budget-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      category_id: Number(document.getElementById("b-cat").value),
      month: document.getElementById("b-month").value,
      limit_amount: Number(document.getElementById("b-limit").value),
      notes: document.getElementById("b-notes").value,
    };
    try {
      if (b) {
        await apiFetch(`/api/budgets/${b.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Anggaran berhasil diperbarui.");
      } else {
        await apiFetch("/api/budgets", { method: "POST", body: JSON.stringify(payload) });
        showToast("Anggaran berhasil ditambahkan.");
      }
      closeModal();
      renderBudgetsAndCategories();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteBudget(id) {
  if (!confirm("Hapus anggaran ini?")) return;
  try {
    await apiFetch(`/api/budgets/${id}`, { method: "DELETE" });
    showToast("Anggaran dihapus.");
    renderBudgetsAndCategories();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openCategoryModal(catId = null) {
  const c = catId ? state.categories.find((x) => x.id === catId) : null;
  openModal(
    c ? "Edit Kategori" : "Tambah Kategori Baru",
    `
    <form id="cat-modal-form">
      <div class="form-group">
        <label>Nama Kategori</label>
        <input type="text" id="c-name" required value="${c ? escapeHtml(c.name) : ""}" placeholder="Contoh: Kesehatan" />
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Jenis</label>
          <select id="c-type">
            <option value="expense" ${!c || c.type === "expense" ? "selected" : ""}>Pengeluaran</option>
            <option value="income" ${c && c.type === "income" ? "selected" : ""}>Pemasukan</option>
          </select>
        </div>
        <div class="form-group">
          <label>Warna Label</label>
          <input type="color" id="c-color" value="${c ? escapeHtml(c.color) : "#6366f1"}" />
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Kategori</button>
      </div>
    </form>
    `
  );

  document.getElementById("cat-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("c-name").value,
      type: document.getElementById("c-type").value,
      color: document.getElementById("c-color").value,
      icon: "tag",
    };
    try {
      if (c) {
        await apiFetch(`/api/categories/${c.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Kategori diperbarui.");
      } else {
        await apiFetch("/api/categories", { method: "POST", body: JSON.stringify(payload) });
        showToast("Kategori baru ditambahkan.");
      }
      closeModal();
      renderBudgetsAndCategories();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteCategory(id) {
  if (!confirm("Hapus kategori ini?")) return;
  try {
    await apiFetch(`/api/categories/${id}`, { method: "DELETE" });
    showToast("Kategori dihapus.");
    renderBudgetsAndCategories();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// CRUD 4: SAVINGS GOALS
// ---------------------------------------------------------------------------

async function renderGoals() {
  const [goals, wallets] = await Promise.all([
    apiFetch("/api/goals"),
    hasPerm("wallets.read") ? apiFetch("/api/wallets") : Promise.resolve([]),
  ]);
  state.goals = goals;
  state.wallets = wallets;

  const canCreate = hasPerm("goals.create");
  const canUpdate = hasPerm("goals.update");
  const canDelete = hasPerm("goals.delete");

  const cardsHtml = goals.length
    ? goals
        .map(
          (g) => `
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <span class="badge ${g.status === "completed" ? "badge-completed" : "badge-active"}">
                ${g.status === "completed" ? "Tercapai 100%" : "Aktif"}
              </span>
              <small class="muted">${g.deadline ? "Target: " + escapeHtml(g.deadline) : "Tanpa tenggat"}</small>
            </div>
            <h3>${escapeHtml(g.title)}</h3>
            <p class="muted" style="font-size:0.82rem;margin-top:4px;">${escapeHtml(g.notes || "Tidak ada catatan")}</p>
            <div class="progress-track">
              <div class="progress-fill" style="width:${g.progress_percent}%;background:${g.status === "completed" ? "var(--emerald)" : "var(--primary)"}"></div>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.88rem;font-weight:600;">
              <span>${formatRp(g.current_amount)}</span>
              <span>dari ${formatRp(g.target_amount)} (${g.progress_percent}%)</span>
            </div>
            ${
              canUpdate || canDelete
                ? `<div class="actions-cell" style="justify-content:flex-start;margin-top:14px;flex-wrap:wrap;">
                    ${canUpdate ? `<button class="btn btn-emerald btn-sm" onclick="openDepositGoalModal(${g.id})">+ Setor</button>` : ""}
                    ${canUpdate ? `<button class="btn btn-outline btn-sm" onclick="openGoalModal(${g.id})">Edit</button>` : ""}
                    ${canDelete ? `<button class="btn btn-danger btn-sm" onclick="deleteGoal(${g.id})">Hapus</button>` : ""}
                  </div>`
                : ""
            }
          </div>`
        )
        .join("")
    : `<div class="card"><p class="muted">Belum ada target tabungan.</p></div>`;

  document.getElementById("main-content").innerHTML = `
    <div class="toolbar">
      <div><h3>Daftar Target Tabungan (${goals.length})</h3></div>
      ${canCreate ? `<button class="btn btn-primary" id="btn-add-goal">+ Tambah Target</button>` : ""}
    </div>
    <div class="grid-cards">${cardsHtml}</div>
  `;

  const addBtn = document.getElementById("btn-add-goal");
  if (addBtn) addBtn.addEventListener("click", () => openGoalModal());
}

function openGoalModal(goalId = null) {
  const g = goalId ? state.goals.find((x) => x.id === goalId) : null;
  const walletOpts = `<option value="">-- Pilih Dompet (Opsional) --</option>` + state.wallets
    .map((w) => `<option value="${w.id}" ${g && g.wallet_id === w.id ? "selected" : ""}>${escapeHtml(w.name)}</option>`)
    .join("");

  openModal(
    g ? "Edit Target Tabungan" : "Buat Target Tabungan",
    `
    <form id="goal-modal-form">
      <div class="form-group">
        <label>Nama Target</label>
        <input type="text" id="g-title" required value="${g ? escapeHtml(g.title) : ""}" placeholder="Contoh: Dana Pendidikan S2" />
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Target Nominal (Rp)</label>
          <input type="number" id="g-target" min="1000" step="any" required value="${g ? g.target_amount : ""}" />
        </div>
        <div class="form-group">
          <label>Dana Terkumpul Saat Ini (Rp)</label>
          <input type="number" id="g-current" min="0" step="any" required value="${g ? g.current_amount : 0}" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Tenggat Waktu</label>
          <input type="date" id="g-deadline" value="${g ? escapeHtml(g.deadline || "") : ""}" />
        </div>
        <div class="form-group">
          <label>Dompet Penyimpanan</label>
          <select id="g-wallet">${walletOpts}</select>
        </div>
      </div>
      <div class="form-group">
        <label>Catatan</label>
        <input type="text" id="g-notes" value="${g ? escapeHtml(g.notes || "") : ""}" placeholder="Opsional" />
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Target</button>
      </div>
    </form>
    `
  );

  document.getElementById("goal-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const wVal = document.getElementById("g-wallet").value;
    const payload = {
      title: document.getElementById("g-title").value,
      target_amount: Number(document.getElementById("g-target").value),
      current_amount: Number(document.getElementById("g-current").value),
      deadline: document.getElementById("g-deadline").value,
      wallet_id: wVal ? Number(wVal) : null,
      notes: document.getElementById("g-notes").value,
      status: g ? g.status : "active",
    };
    try {
      if (g) {
        await apiFetch(`/api/goals/${g.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Target tabungan diperbarui.");
      } else {
        await apiFetch("/api/goals", { method: "POST", body: JSON.stringify(payload) });
        showToast("Target tabungan baru dibuat.");
      }
      closeModal();
      renderGoals();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function openDepositGoalModal(goalId) {
  const g = state.goals.find((x) => x.id === goalId);
  openModal(
    `Setor Dana: ${g.title}`,
    `
    <form id="goal-deposit-form">
      <p class="muted" style="margin-bottom:12px;">Terkumpul saat ini: <strong>${formatRp(g.current_amount)}</strong> dari ${formatRp(g.target_amount)}</p>
      <div class="form-group">
        <label>Jumlah Setoran (Rp)</label>
        <input type="number" id="dep-amount" min="1000" step="any" required placeholder="Contoh: 500000" />
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-emerald">Tambah Setoran</button>
      </div>
    </form>
    `
  );
  document.getElementById("goal-deposit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/api/goals/${goalId}/deposit`, {
        method: "POST",
        body: JSON.stringify({ amount: Number(document.getElementById("dep-amount").value) }),
      });
      showToast("Setoran tabungan berhasil dicatat!");
      closeModal();
      renderGoals();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteGoal(id) {
  if (!confirm("Hapus target tabungan ini?")) return;
  try {
    await apiFetch(`/api/goals/${id}`, { method: "DELETE" });
    showToast("Target tabungan dihapus.");
    renderGoals();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// REPORTS & EXPORT
// ---------------------------------------------------------------------------

async function renderReports() {
  const rep = await apiFetch(`/api/reports/summary?month=${encodeURIComponent(state.currentMonth)}`);
  const canExport = hasPerm("reports.export");

  const catRows = rep.by_category.length
    ? rep.by_category
        .map(
          (c) => `
          <tr>
            <td><strong>${escapeHtml(c.category_name)}</strong></td>
            <td><span class="badge ${c.type === "income" ? "badge-income" : "badge-expense"}">${c.type === "income" ? "Pemasukan" : "Pengeluaran"}</span></td>
            <td>${c.tx_count}</td>
            <td class="text-right"><strong>${formatRp(c.total_amount)}</strong></td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="muted">Belum ada transaksi pada bulan ini.</td></tr>`;

  const walletRows = rep.by_wallet
    .map(
      (w) => `
      <tr>
        <td><strong>${escapeHtml(w.wallet_name)}</strong></td>
        <td>${escapeHtml(w.wallet_type.toUpperCase())}</td>
        <td class="text-right text-income">${formatRp(w.month_in)}</td>
        <td class="text-right text-expense">${formatRp(w.month_out)}</td>
        <td class="text-right"><strong>${formatRp(w.balance)}</strong></td>
      </tr>`
    )
    .join("");

  document.getElementById("main-content").innerHTML = `
    <div class="toolbar">
      <div class="filter-group">
        <label>Bulan Laporan:</label>
        <input type="month" id="rep-month" value="${escapeHtml(state.currentMonth)}" />
      </div>
      ${
        canExport
          ? `<a class="btn btn-emerald" href="/api/reports/export?month=${encodeURIComponent(state.currentMonth)}&token=${encodeURIComponent(state.token)}" target="_blank">Unduh Laporan CSV</a>`
          : ""
      }
    </div>

    <div class="kpi-grid" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
      <div class="kpi-card">
        <div class="kpi-label">Total Pemasukan (${escapeHtml(rep.month)})</div>
        <div class="kpi-value text-income">${formatRp(rep.total_income)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Total Pengeluaran (${escapeHtml(rep.month)})</div>
        <div class="kpi-value text-expense">${formatRp(rep.total_expense)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Surplus / Tabungan Bersih</div>
        <div class="kpi-value" style="color:var(--primary)">${formatRp(rep.net_savings)}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header"><h3>Rekapitulasi per Kategori</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Kategori</th><th>Jenis</th><th>Jumlah Tx</th><th class="text-right">Total</th></tr></thead>
            <tbody>${catRows}</tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-header"><h3>Rekapitulasi Arus Kas Dompet</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Dompet</th><th>Tipe</th><th class="text-right">Masuk</th><th class="text-right">Keluar</th><th class="text-right">Saldo</th></tr></thead>
            <tbody>${walletRows}</tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  document.getElementById("rep-month").addEventListener("change", (e) => {
    state.currentMonth = e.target.value || state.currentMonth;
    renderReports();
  });
}

// ---------------------------------------------------------------------------
// CRUD 5: RBAC MATRIX, ROLES & USERS MANAGEMENT
// ---------------------------------------------------------------------------

async function renderRbacAndUsers() {
  const canRbac = hasPerm("rbac.manage");
  const canUsers = hasPerm("users.manage");

  const [roles, perms, users] = await Promise.all([
    canRbac ? apiFetch("/api/rbac/roles") : Promise.resolve([]),
    canRbac ? apiFetch("/api/rbac/permissions") : Promise.resolve([]),
    canUsers ? apiFetch("/api/users") : Promise.resolve([]),
  ]);
  state.roles = roles;
  state.permissions = perms;
  state.users = users;

  // Group permissions by module
  const modules = {};
  perms.forEach((p) => {
    if (!modules[p.module]) modules[p.module] = [];
    modules[p.module].push(p);
  });

  const matrixHeaders = roles
    .map((r) => `<th style="text-align:center;">${escapeHtml(r.display_name)}<br><small class="muted">${escapeHtml(r.name)}</small></th>`)
    .join("");

  let matrixBody = "";
  Object.entries(modules).forEach(([modName, modPerms]) => {
    matrixBody += `<tr><td colspan="${roles.length + 1}" style="background:#eef2ff;font-weight:700;color:#3730a3;">Modul: ${escapeHtml(modName)}</td></tr>`;
    modPerms.forEach((p) => {
      const cols = roles
        .map((r) => {
          const checked = r.permissions.includes(p.code) ? "checked" : "";
          const locked = r.name === "admin" && (p.code === "rbac.manage" || p.code === "users.manage") ? "disabled" : "";
          return `<td style="text-align:center;">
            <input type="checkbox" class="rbac-checkbox" data-role-id="${r.id}" data-perm-code="${escapeHtml(p.code)}" ${checked} ${locked} />
          </td>`;
        })
        .join("");
      matrixBody += `
        <tr>
          <td>
            <strong>${escapeHtml(p.code)}</strong>
            <div class="muted" style="font-size:0.78rem;">${escapeHtml(p.description)}</div>
          </td>
          ${cols}
        </tr>`;
    });
  });

  const roleCards = roles
    .map(
      (r) => `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <span class="badge ${roleBadgeClass(r.name)}">${escapeHtml(r.name)}</span>
          <small class="muted">${r.user_count} user • ${r.permissions.length} izin</small>
        </div>
        <h3>${escapeHtml(r.display_name)}</h3>
        <p class="muted" style="font-size:0.85rem;margin:6px 0 12px;">${escapeHtml(r.description)}</p>
        <div class="actions-cell" style="justify-content:flex-start;">
          <button class="btn btn-outline btn-sm" onclick="openRoleModal(${r.id})">Edit Info</button>
          ${!r.is_system ? `<button class="btn btn-danger btn-sm" onclick="deleteRole(${r.id})">Hapus Role</button>` : `<span class="muted" style="font-size:0.78rem;align-self:center;">Role Bawaan</span>`}
        </div>
      </div>`
    )
    .join("");

  const userRows = users
    .map(
      (u) => `
      <tr>
        <td><strong>${escapeHtml(u.full_name)}</strong></td>
        <td>${escapeHtml(u.email)}</td>
        <td><span class="badge ${roleBadgeClass(u.role_name)}">${escapeHtml(u.role_display_name)}</span></td>
        <td><span class="badge ${u.is_active ? "badge-completed" : "badge-expense"}">${u.is_active ? "Aktif" : "Nonaktif"}</span></td>
        <td class="actions-cell">
          <button class="btn btn-outline btn-sm" onclick="openUserModal(${u.id})">Edit</button>
          ${u.id !== state.user.id ? `<button class="btn btn-danger btn-sm" onclick="deleteUser(${u.id})">Hapus</button>` : ""}
        </td>
      </tr>`
    )
    .join("");

  document.getElementById("main-content").innerHTML = `
    <div class="tabs-bar">
      ${canRbac ? `<button class="tab-btn ${state.rbacTab === "matrix" ? "active" : ""}" id="tab-rbac-matrix">Matriks Izin RBAC</button>` : ""}
      ${canRbac ? `<button class="tab-btn ${state.rbacTab === "roles" ? "active" : ""}" id="tab-rbac-roles">Kelola Role (${roles.length})</button>` : ""}
      ${canUsers ? `<button class="tab-btn ${state.rbacTab === "users" ? "active" : ""}" id="tab-rbac-users">Manajemen Pengguna (${users.length})</button>` : ""}
    </div>

    <div id="panel-rbac-matrix" class="${state.rbacTab === "matrix" && canRbac ? "" : "hidden"}">
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Matriks Pengelolaan RBAC (Role-Based Access Control)</h3>
            <p class="muted">Centang atau hapus centang izin per Role, lalu klik Simpan untuk menerapkan secara real-time.</p>
          </div>
          <button class="btn btn-primary" id="btn-save-rbac">Simpan Matriks RBAC</button>
        </div>
        <div class="table-wrap">
          <table class="rbac-matrix-table">
            <thead>
              <tr><th>Permission / Modul</th>${matrixHeaders}</tr>
            </thead>
            <tbody>${matrixBody}</tbody>
          </table>
        </div>
      </div>
    </div>

    <div id="panel-rbac-roles" class="${state.rbacTab === "roles" && canRbac ? "" : "hidden"}">
      <div class="toolbar" style="margin-bottom:16px;">
        <div><h3>Daftar Role Sistem &amp; Custom</h3></div>
        <button class="btn btn-primary" id="btn-add-role">+ Tambah Role Baru</button>
      </div>
      <div class="grid-cards">${roleCards}</div>
    </div>

    <div id="panel-rbac-users" class="${state.rbacTab === "users" && canUsers ? "" : "hidden"}">
      <div class="card">
        <div class="card-header">
          <h3>Daftar Akun Pengguna</h3>
          <button class="btn btn-primary" id="btn-add-user">+ Tambah Pengguna</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Nama Lengkap</th><th>Email</th><th>Role</th><th>Status</th><th class="text-right">Aksi</th></tr>
            </thead>
            <tbody>${userRows}</tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  document.getElementById("tab-rbac-matrix")?.addEventListener("click", () => { state.rbacTab = "matrix"; renderRbacAndUsers(); });
  document.getElementById("tab-rbac-roles")?.addEventListener("click", () => { state.rbacTab = "roles"; renderRbacAndUsers(); });
  document.getElementById("tab-rbac-users")?.addEventListener("click", () => { state.rbacTab = "users"; renderRbacAndUsers(); });

  document.getElementById("btn-save-rbac")?.addEventListener("click", saveRbacMatrix);
  document.getElementById("btn-add-role")?.addEventListener("click", () => openRoleModal());
  document.getElementById("btn-add-user")?.addEventListener("click", () => openUserModal());
}

async function saveRbacMatrix() {
  try {
    for (const role of state.roles) {
      const boxes = document.querySelectorAll(`.rbac-checkbox[data-role-id="${role.id}"]`);
      const selected = [];
      boxes.forEach((cb) => {
        if (cb.checked) selected.push(cb.getAttribute("data-perm-code"));
      });
      await apiFetch(`/api/rbac/roles/${role.id}/permissions`, {
        method: "PUT",
        body: JSON.stringify({ permission_codes: selected }),
      });
    }
    state.user = await apiFetch("/api/auth/me");
    renderUserChrome();
    applySidebarRBAC();
    showToast("Matriks RBAC berhasil disimpan & diterapkan!");
    renderRbacAndUsers();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openRoleModal(roleId = null) {
  const r = roleId ? state.roles.find((x) => x.id === roleId) : null;
  openModal(
    r ? "Edit Role" : "Tambah Role Baru",
    `
    <form id="role-modal-form">
      ${
        !r
          ? `<div class="form-group">
              <label>Kode Role (huruf kecil, tanpa spasi)</label>
              <input type="text" id="r-name" required pattern="^[a-z0-9_-]+$" placeholder="contoh: staf_keuangan" />
            </div>`
          : ""
      }
      <div class="form-group">
        <label>Nama Tampilan Role</label>
        <input type="text" id="r-display" required value="${r ? escapeHtml(r.display_name) : ""}" placeholder="Contoh: Staf Keuangan" />
      </div>
      <div class="form-group">
        <label>Deskripsi</label>
        <textarea id="r-desc" rows="3" required placeholder="Jelaskan wewenang role ini...">${r ? escapeHtml(r.description) : ""}</textarea>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Role</button>
      </div>
    </form>
    `
  );

  document.getElementById("role-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      if (r) {
        await apiFetch(`/api/rbac/roles/${r.id}`, {
          method: "PUT",
          body: JSON.stringify({
            display_name: document.getElementById("r-display").value,
            description: document.getElementById("r-desc").value,
          }),
        });
        showToast("Role diperbarui.");
      } else {
        await apiFetch("/api/rbac/roles", {
          method: "POST",
          body: JSON.stringify({
            name: document.getElementById("r-name").value,
            display_name: document.getElementById("r-display").value,
            description: document.getElementById("r-desc").value,
          }),
        });
        showToast("Role baru berhasil dibuat. Atur izinnya di Matriks RBAC.");
      }
      closeModal();
      renderRbacAndUsers();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteRole(id) {
  if (!confirm("Hapus role custom ini?")) return;
  try {
    await apiFetch(`/api/rbac/roles/${id}`, { method: "DELETE" });
    showToast("Role berhasil dihapus.");
    renderRbacAndUsers();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openUserModal(userId = null) {
  const u = userId ? state.users.find((x) => x.id === userId) : null;
  const roleOpts = state.roles
    .map((r) => `<option value="${r.id}" ${u && u.role_id === r.id ? "selected" : ""}>${escapeHtml(r.display_name)} (${escapeHtml(r.name)})</option>`)
    .join("");

  openModal(
    u ? "Edit Pengguna" : "Tambah Pengguna Baru",
    `
    <form id="user-modal-form">
      <div class="form-group">
        <label>Nama Lengkap</label>
        <input type="text" id="u-name" required value="${u ? escapeHtml(u.full_name) : ""}" />
      </div>
      <div class="form-group">
        <label>Email</label>
        <input type="email" id="u-email" required value="${u ? escapeHtml(u.email) : ""}" />
      </div>
      <div class="form-row">
        <div class="form-group">
          <label>Role RBAC</label>
          <select id="u-role" required>${roleOpts}</select>
        </div>
        <div class="form-group">
          <label>Status Akun</label>
          <select id="u-active">
            <option value="1" ${!u || u.is_active ? "selected" : ""}>Aktif</option>
            <option value="0" ${u && !u.is_active ? "selected" : ""}>Nonaktif</option>
          </select>
        </div>
      </div>
      <div class="form-group">
        <label>${u ? "Password Baru (Kosongkan jika tidak diubah)" : "Password (min. 6 karakter)"}</label>
        <input type="password" id="u-pass" ${u ? "" : "required minlength='6'"} placeholder="Minimal 6 karakter" />
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-outline" onclick="closeModal()">Batal</button>
        <button type="submit" class="btn btn-primary">Simpan Pengguna</button>
      </div>
    </form>
    `
  );

  document.getElementById("user-modal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const pass = document.getElementById("u-pass").value;
    const payload = {
      full_name: document.getElementById("u-name").value,
      email: document.getElementById("u-email").value,
      role_id: Number(document.getElementById("u-role").value),
      is_active: document.getElementById("u-active").value === "1",
    };
    if (pass) payload.password = pass;

    try {
      if (u) {
        await apiFetch(`/api/users/${u.id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Data pengguna diperbarui.");
      } else {
        await apiFetch("/api/users", { method: "POST", body: JSON.stringify(payload) });
        showToast("Pengguna baru ditambahkan.");
      }
      closeModal();
      renderRbacAndUsers();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function deleteUser(id) {
  if (!confirm("Hapus pengguna ini?")) return;
  try {
    await apiFetch(`/api/users/${id}`, { method: "DELETE" });
    showToast("Pengguna berhasil dihapus.");
    renderRbacAndUsers();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// AUDIT LOGS
// ---------------------------------------------------------------------------

async function renderAuditLogs() {
  const logs = await apiFetch("/api/audit-logs?limit=60");
  const rows = logs
    .map(
      (l) => `
      <tr>
        <td>${escapeHtml(l.created_at)}</td>
        <td><strong>${escapeHtml(l.user_email)}</strong></td>
        <td><span class="badge ${roleBadgeClass(l.role_name)}">${escapeHtml(l.role_name)}</span></td>
        <td><span class="badge badge-active">${escapeHtml(l.action)}</span></td>
        <td>${escapeHtml(l.resource)}</td>
        <td>${escapeHtml(l.detail)}</td>
      </tr>`
    )
    .join("");

  document.getElementById("main-content").innerHTML = `
    <div class="card">
      <div class="card-header">
        <h3>Riwayat Aktivitas &amp; Audit Keamanan Sistem</h3>
        <button class="btn btn-outline btn-sm" id="btn-refresh-audit">Muat Ulang</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Waktu</th><th>Pengguna</th><th>Role</th><th>Aksi</th><th>Resource</th><th>Detail Aktivitas</th></tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>
  `;
  document.getElementById("btn-refresh-audit").addEventListener("click", renderAuditLogs);
}

// ---------------------------------------------------------------------------
// EVENT LISTENERS & INIT
// ---------------------------------------------------------------------------

document.querySelectorAll(".auth-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    const target = tab.dataset.authTab;
    document.querySelectorAll(".auth-tab").forEach((t) => t.classList.toggle("active", t === tab));
    document.getElementById("login-form").classList.toggle("hidden", target !== "login");
    document.getElementById("register-form").classList.toggle("hidden", target !== "register");
  });
});

document.querySelectorAll(".demo-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const email = btn.dataset.demoEmail;
    const password = btn.dataset.demoPass;
    document.getElementById("login-email").value = email;
    document.getElementById("login-password").value = password;
    try {
      const res = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      state.token = res.access_token;
      state.user = res.user;
      localStorage.setItem("dompetku_token", state.token);
      showToast(`Login berhasil sebagai ${res.user.role_display_name}`);
      showAppShell();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: document.getElementById("login-email").value,
        password: document.getElementById("login-password").value,
      }),
    });
    state.token = res.access_token;
    state.user = res.user;
    localStorage.setItem("dompetku_token", state.token);
    showToast(`Selamat datang, ${res.user.full_name}!`);
    showAppShell();
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("register-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        full_name: document.getElementById("reg-name").value,
        email: document.getElementById("reg-email").value,
        password: document.getElementById("reg-password").value,
      }),
    });
    state.token = res.access_token;
    state.user = res.user;
    localStorage.setItem("dompetku_token", state.token);
    showToast("Registrasi berhasil!");
    showAppShell();
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.view));
});

document.getElementById("logout-btn").addEventListener("click", () => logout(false));
document.getElementById("modal-close-btn").addEventListener("click", closeModal);
document.getElementById("modal-backdrop").addEventListener("click", (e) => {
  if (e.target.id === "modal-backdrop") closeModal();
});
document.getElementById("open-sidebar-btn").addEventListener("click", () => {
  document.getElementById("sidebar").classList.add("open");
});
document.getElementById("close-sidebar-btn").addEventListener("click", () => {
  document.getElementById("sidebar").classList.remove("open");
});

bootstrapSession();
