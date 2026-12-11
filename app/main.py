import csv
import io
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_permission,
    verify_password,
)
from app.database import get_db, init_db, log_audit
from app.schemas import (
    BudgetCreate,
    BudgetUpdate,
    CategoryCreate,
    CategoryUpdate,
    GoalCreate,
    GoalDepositRequest,
    GoalUpdate,
    LoginRequest,
    RegisterRequest,
    RoleCreate,
    RolePermissionsUpdate,
    RoleUpdate,
    TransactionCreate,
    TransactionUpdate,
    UserCreate,
    UserUpdate,
    WalletCreate,
    WalletUpdate,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def apply_wallet_delta(conn, wallet_id: int, tx_type: str, amount: float, revert: bool = False) -> None:
    """Adjust wallet balance atomically when a transaction is created, updated, or deleted."""
    sign = 1 if tx_type == "income" else -1
    if revert:
        sign *= -1
    conn.execute(
        "UPDATE wallets SET balance = balance + ?, updated_at = ? WHERE id = ?",
        (sign * amount, now_str(), wallet_id),
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="DompetKu - Sistem Informasi Keuangan Pribadi",
    description="Aplikasi Manajemen Keuangan Pribadi dengan Multi-CRUD, 3+ Role, dan RBAC Dinamis",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "DompetKu Personal Finance RBAC", "timestamp": now_str()}


# ---------------------------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------------------------


@app.post("/api/auth/login")
def login(body: LoginRequest):
    email = body.email.strip().lower()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.full_name, u.email, u.password_hash, u.role_id, u.is_active,
                   r.name AS role_name, r.display_name AS role_display_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE LOWER(u.email) = ?
            """,
            (email,),
        ).fetchone()

        if not row or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email atau password salah")
        if not row["is_active"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Akun sedang dinonaktifkan oleh Administrator")

        perms = [
            p["code"]
            for p in conn.execute(
                """
                SELECT p.code
                FROM role_permissions rp
                JOIN permissions p ON p.id = rp.permission_id
                WHERE rp.role_id = ?
                ORDER BY p.code
                """,
                (row["role_id"],),
            ).fetchall()
        ]
        log_audit(conn, row["id"], row["email"], row["role_name"], "LOGIN", "auth", f"Login berhasil sebagai {row['role_display_name']}")

        token = create_access_token(row["id"], row["email"])
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": row["id"],
                "full_name": row["full_name"],
                "email": row["email"],
                "role_id": row["role_id"],
                "role_name": row["role_name"],
                "role_display_name": row["role_display_name"],
                "permissions": perms,
            },
        }


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest):
    email = body.email.strip().lower()
    with get_db() as conn:
        exists = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email sudah terdaftar")

        member_role = conn.execute("SELECT id, name, display_name FROM roles WHERE name = 'member'").fetchone()
        if not member_role:
            member_role = conn.execute("SELECT id, name, display_name FROM roles ORDER BY id LIMIT 1").fetchone()

        cur = conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role_id, is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (body.full_name.strip(), email, hash_password(body.password), member_role["id"], now_str()),
        )
        new_id = cur.lastrowid
        log_audit(conn, new_id, email, member_role["name"], "REGISTER", "auth", "Registrasi akun baru (default role: Pemilik Keuangan)")
        token = create_access_token(new_id, email)
        perms = [
            p["code"]
            for p in conn.execute(
                "SELECT p.code FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id WHERE rp.role_id = ?",
                (member_role["id"],),
            ).fetchall()
        ]
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": new_id,
                "full_name": body.full_name.strip(),
                "email": email,
                "role_id": member_role["id"],
                "role_name": member_role["name"],
                "role_display_name": member_role["display_name"],
                "permissions": perms,
            },
        }


@app.get("/api/auth/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user


# ---------------------------------------------------------------------------
# DASHBOARD
# ---------------------------------------------------------------------------


@app.get("/api/dashboard")
def get_dashboard(month: Optional[str] = Query(default=None), current_user: dict = Depends(get_current_user)):
    target_month = month or datetime.now().strftime("%Y-%m")
    with get_db() as conn:
        total_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) AS total FROM wallets").fetchone()["total"]

        month_stats = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount ELSE 0 END), 0) AS income,
                COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount ELSE 0 END), 0) AS expense,
                COUNT(*) AS tx_count
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
            """,
            (target_month,),
        ).fetchone()

        wallets = [dict(r) for r in conn.execute("SELECT * FROM wallets ORDER BY balance DESC").fetchall()]

        recent_tx = [
            dict(r)
            for r in conn.execute(
                """
                SELECT t.*, w.name AS wallet_name, c.name AS category_name, c.color AS category_color
                FROM transactions t
                JOIN wallets w ON w.id = t.wallet_id
                JOIN categories c ON c.id = t.category_id
                ORDER BY t.tx_date DESC, t.id DESC
                LIMIT 6
                """
            ).fetchall()
        ]

        expense_by_category = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.name, c.color, COALESCE(SUM(t.amount), 0) AS total
                FROM transactions t
                JOIN categories c ON c.id = t.category_id
                WHERE t.tx_type = 'expense' AND substr(t.tx_date, 1, 7) = ?
                GROUP BY c.id, c.name, c.color
                ORDER BY total DESC
                """,
                (target_month,),
            ).fetchall()
        ]

        monthly_series = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    substr(tx_date, 1, 7) AS month,
                    COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount ELSE 0 END), 0) AS income,
                    COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount ELSE 0 END), 0) AS expense
                FROM transactions
                GROUP BY substr(tx_date, 1, 7)
                ORDER BY month ASC
                LIMIT 6
                """
            ).fetchall()
        ]

        goals_summary = [
            dict(r)
            for r in conn.execute(
                "SELECT id, title, target_amount, current_amount, status, deadline FROM savings_goals ORDER BY id DESC LIMIT 4"
            ).fetchall()
        ]

        return {
            "month": target_month,
            "total_balance": total_balance,
            "month_income": month_stats["income"],
            "month_expense": month_stats["expense"],
            "net_cashflow": month_stats["income"] - month_stats["expense"],
            "month_tx_count": month_stats["tx_count"],
            "wallets": wallets,
            "recent_transactions": recent_tx,
            "expense_by_category": expense_by_category,
            "monthly_series": monthly_series,
            "goals": goals_summary,
        }


# ---------------------------------------------------------------------------
# CRUD 1: WALLETS (Dompet / Rekening)
# ---------------------------------------------------------------------------


@app.get("/api/wallets")
def list_wallets(current_user: dict = Depends(require_permission("wallets.read"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT w.*, u.full_name AS owner_name,
                   (SELECT COUNT(*) FROM transactions t WHERE t.wallet_id = w.id) AS tx_count
            FROM wallets w
            JOIN users u ON u.id = w.user_id
            ORDER BY w.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/wallets", status_code=status.HTTP_201_CREATED)
def create_wallet(body: WalletCreate, current_user: dict = Depends(require_permission("wallets.create"))):
    now = now_str()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO wallets (user_id, name, wallet_type, account_number, balance, color, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (current_user["id"], body.name.strip(), body.wallet_type, (body.account_number or "").strip(), body.balance, body.color, now, now),
        )
        wid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "wallet", f"Membuat dompet '{body.name}' dengan saldo Rp {body.balance:,.0f}")
        row = conn.execute("SELECT * FROM wallets WHERE id = ?", (wid,)).fetchone()
        return dict(row)


@app.put("/api/wallets/{wallet_id}")
def update_wallet(wallet_id: int, body: WalletUpdate, current_user: dict = Depends(require_permission("wallets.update"))):
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM wallets WHERE id = ?", (wallet_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Dompet tidak ditemukan")
        conn.execute(
            """
            UPDATE wallets
            SET name = ?, wallet_type = ?, account_number = ?, balance = ?, color = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.name.strip(), body.wallet_type, (body.account_number or "").strip(), body.balance, body.color, now_str(), wallet_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "wallet", f"Mengubah dompet #{wallet_id} menjadi '{body.name}'")
        row = conn.execute("SELECT * FROM wallets WHERE id = ?", (wallet_id,)).fetchone()
        return dict(row)


@app.delete("/api/wallets/{wallet_id}")
def delete_wallet(wallet_id: int, current_user: dict = Depends(require_permission("wallets.delete"))):
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM wallets WHERE id = ?", (wallet_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Dompet tidak ditemukan")
        tx_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM transactions WHERE wallet_id = ?", (wallet_id,)).fetchone()["cnt"]
        if tx_cnt > 0:
            raise HTTPException(status_code=400, detail=f"Dompet tidak dapat dihapus karena masih memiliki {tx_cnt} transaksi terkait.")
        conn.execute("DELETE FROM wallets WHERE id = ?", (wallet_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "wallet", f"Menghapus dompet '{existing['name']}'")
        return {"message": "Dompet berhasil dihapus"}


# ---------------------------------------------------------------------------
# CRUD 2: TRANSACTIONS (Transaksi Keuangan)
# ---------------------------------------------------------------------------


@app.get("/api/transactions")
def list_transactions(
    tx_type: Optional[str] = Query(default=None),
    wallet_id: Optional[int] = Query(default=None),
    category_id: Optional[int] = Query(default=None),
    month: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: dict = Depends(require_permission("transactions.read")),
):
    query = """
        SELECT t.*, w.name AS wallet_name, w.color AS wallet_color,
               c.name AS category_name, c.color AS category_color,
               u.full_name AS created_by
        FROM transactions t
        JOIN wallets w ON w.id = t.wallet_id
        JOIN categories c ON c.id = t.category_id
        JOIN users u ON u.id = t.user_id
        WHERE 1=1
    """
    params = []
    if tx_type in ("income", "expense"):
        query += " AND t.tx_type = ?"
        params.append(tx_type)
    if wallet_id:
        query += " AND t.wallet_id = ?"
        params.append(wallet_id)
    if category_id:
        query += " AND t.category_id = ?"
        params.append(category_id)
    if month:
        query += " AND substr(t.tx_date, 1, 7) = ?"
        params.append(month)
    if search:
        query += " AND (LOWER(t.description) LIKE ? OR LOWER(t.notes) LIKE ? OR LOWER(c.name) LIKE ?)"
        like = f"%{search.strip().lower()}%"
        params.extend([like, like, like])

    query += " ORDER BY t.tx_date DESC, t.id DESC"
    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/transactions", status_code=status.HTTP_201_CREATED)
def create_transaction(body: TransactionCreate, current_user: dict = Depends(require_permission("transactions.create"))):
    now = now_str()
    with get_db() as conn:
        wallet = conn.execute("SELECT * FROM wallets WHERE id = ?", (body.wallet_id,)).fetchone()
        if not wallet:
            raise HTTPException(status_code=404, detail="Dompet tidak ditemukan")
        category = conn.execute("SELECT * FROM categories WHERE id = ?", (body.category_id,)).fetchone()
        if not category:
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")

        cur = conn.execute(
            """
            INSERT INTO transactions (user_id, wallet_id, category_id, tx_type, amount, tx_date, description, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (current_user["id"], body.wallet_id, body.category_id, body.tx_type, body.amount, body.tx_date, body.description.strip(), (body.notes or "").strip(), now, now),
        )
        tx_id = cur.lastrowid
        apply_wallet_delta(conn, body.wallet_id, body.tx_type, body.amount, revert=False)
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "transaction", f"Mencatat {body.tx_type} '{body.description}' sebesar Rp {body.amount:,.0f}")
        row = conn.execute(
            """
            SELECT t.*, w.name AS wallet_name, c.name AS category_name, c.color AS category_color
            FROM transactions t
            JOIN wallets w ON w.id = t.wallet_id
            JOIN categories c ON c.id = t.category_id
            WHERE t.id = ?
            """,
            (tx_id,),
        ).fetchone()
        return dict(row)


@app.put("/api/transactions/{tx_id}")
def update_transaction(tx_id: int, body: TransactionUpdate, current_user: dict = Depends(require_permission("transactions.update"))):
    with get_db() as conn:
        old_tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not old_tx:
            raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")
        if not conn.execute("SELECT id FROM wallets WHERE id = ?", (body.wallet_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Dompet tidak ditemukan")
        if not conn.execute("SELECT id FROM categories WHERE id = ?", (body.category_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")

        # Revert old balance delta, then apply new balance delta
        apply_wallet_delta(conn, old_tx["wallet_id"], old_tx["tx_type"], old_tx["amount"], revert=True)
        apply_wallet_delta(conn, body.wallet_id, body.tx_type, body.amount, revert=False)

        conn.execute(
            """
            UPDATE transactions
            SET wallet_id = ?, category_id = ?, tx_type = ?, amount = ?, tx_date = ?, description = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.wallet_id, body.category_id, body.tx_type, body.amount, body.tx_date, body.description.strip(), (body.notes or "").strip(), now_str(), tx_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "transaction", f"Memperbarui transaksi #{tx_id} '{body.description}' (Rp {body.amount:,.0f})")
        row = conn.execute(
            """
            SELECT t.*, w.name AS wallet_name, c.name AS category_name, c.color AS category_color
            FROM transactions t
            JOIN wallets w ON w.id = t.wallet_id
            JOIN categories c ON c.id = t.category_id
            WHERE t.id = ?
            """,
            (tx_id,),
        ).fetchone()
        return dict(row)


@app.delete("/api/transactions/{tx_id}")
def delete_transaction(tx_id: int, current_user: dict = Depends(require_permission("transactions.delete"))):
    with get_db() as conn:
        old_tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not old_tx:
            raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")
        apply_wallet_delta(conn, old_tx["wallet_id"], old_tx["tx_type"], old_tx["amount"], revert=True)
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "transaction", f"Menghapus transaksi #{tx_id} '{old_tx['description']}' (Rp {old_tx['amount']:,.0f})")
        return {"message": "Transaksi berhasil dihapus"}


# ---------------------------------------------------------------------------
# CRUD 3: CATEGORIES & BUDGETS (Kategori & Anggaran Bulanan)
# ---------------------------------------------------------------------------


@app.get("/api/categories")
def list_categories(current_user: dict = Depends(get_current_user)):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT c.*, (SELECT COUNT(*) FROM transactions t WHERE t.category_id = c.id) AS tx_count
            FROM categories c
            ORDER BY c.type ASC, c.name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/categories", status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryCreate, current_user: dict = Depends(require_permission("budgets.create"))):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO categories (name, type, icon, color, created_at) VALUES (?, ?, ?, ?, ?)",
            (body.name.strip(), body.type, body.icon, body.color, now_str()),
        )
        cid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "category", f"Menambah kategori '{body.name}' ({body.type})")
        return dict(conn.execute("SELECT * FROM categories WHERE id = ?", (cid,)).fetchone())


@app.put("/api/categories/{cat_id}")
def update_category(cat_id: int, body: CategoryUpdate, current_user: dict = Depends(require_permission("budgets.update"))):
    with get_db() as conn:
        if not conn.execute("SELECT id FROM categories WHERE id = ?", (cat_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
        conn.execute(
            "UPDATE categories SET name = ?, type = ?, icon = ?, color = ? WHERE id = ?",
            (body.name.strip(), body.type, body.icon, body.color, cat_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "category", f"Mengubah kategori #{cat_id} menjadi '{body.name}'")
        return dict(conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone())


@app.delete("/api/categories/{cat_id}")
def delete_category(cat_id: int, current_user: dict = Depends(require_permission("budgets.delete"))):
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
        tx_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM transactions WHERE category_id = ?", (cat_id,)).fetchone()["cnt"]
        b_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM budgets WHERE category_id = ?", (cat_id,)).fetchone()["cnt"]
        if tx_cnt > 0 or b_cnt > 0:
            raise HTTPException(status_code=400, detail="Kategori masih digunakan oleh transaksi atau anggaran")
        conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "category", f"Menghapus kategori '{existing['name']}'")
        return {"message": "Kategori berhasil dihapus"}


@app.get("/api/budgets")
def list_budgets(month: Optional[str] = Query(default=None), current_user: dict = Depends(require_permission("budgets.read"))):
    target_month = month or datetime.now().strftime("%Y-%m")
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT b.*, c.name AS category_name, c.color AS category_color,
                   COALESCE((
                       SELECT SUM(t.amount)
                       FROM transactions t
                       WHERE t.category_id = b.category_id
                         AND t.tx_type = 'expense'
                         AND substr(t.tx_date, 1, 7) = b.month
                   ), 0) AS spent_amount
            FROM budgets b
            JOIN categories c ON c.id = b.category_id
            WHERE b.month = ?
            ORDER BY b.id DESC
            """,
            (target_month,),
        ).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            limit_amt = item["limit_amount"] or 1
            item["percent_used"] = round((item["spent_amount"] / limit_amt) * 100, 1)
            item["remaining"] = item["limit_amount"] - item["spent_amount"]
            result.append(item)
        return result


@app.post("/api/budgets", status_code=status.HTTP_201_CREATED)
def create_budget(body: BudgetCreate, current_user: dict = Depends(require_permission("budgets.create"))):
    now = now_str()
    with get_db() as conn:
        cat = conn.execute("SELECT * FROM categories WHERE id = ?", (body.category_id,)).fetchone()
        if not cat:
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
        dup = conn.execute("SELECT id FROM budgets WHERE category_id = ? AND month = ?", (body.category_id, body.month)).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail="Anggaran untuk kategori dan bulan ini sudah ada")
        cur = conn.execute(
            """
            INSERT INTO budgets (user_id, category_id, month, limit_amount, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (current_user["id"], body.category_id, body.month, body.limit_amount, (body.notes or "").strip(), now, now),
        )
        bid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "budget", f"Menetapkan anggaran '{cat['name']}' ({body.month}) sebesar Rp {body.limit_amount:,.0f}")
        return dict(conn.execute("SELECT * FROM budgets WHERE id = ?", (bid,)).fetchone())


@app.put("/api/budgets/{budget_id}")
def update_budget(budget_id: int, body: BudgetUpdate, current_user: dict = Depends(require_permission("budgets.update"))):
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Anggaran tidak ditemukan")
        dup = conn.execute(
            "SELECT id FROM budgets WHERE category_id = ? AND month = ? AND id != ?",
            (body.category_id, body.month, budget_id),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail="Kombinasi kategori & bulan sudah memiliki anggaran")
        conn.execute(
            """
            UPDATE budgets
            SET category_id = ?, month = ?, limit_amount = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.category_id, body.month, body.limit_amount, (body.notes or "").strip(), now_str(), budget_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "budget", f"Memperbarui anggaran #{budget_id} menjadi Rp {body.limit_amount:,.0f}")
        return dict(conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone())


@app.delete("/api/budgets/{budget_id}")
def delete_budget(budget_id: int, current_user: dict = Depends(require_permission("budgets.delete"))):
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Anggaran tidak ditemukan")
        conn.execute("DELETE FROM budgets WHERE id = ?", (budget_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "budget", f"Menghapus anggaran #{budget_id}")
        return {"message": "Anggaran berhasil dihapus"}


# ---------------------------------------------------------------------------
# CRUD 4: SAVINGS GOALS (Target Tabungan)
# ---------------------------------------------------------------------------


@app.get("/api/goals")
def list_goals(current_user: dict = Depends(require_permission("goals.read"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT g.*, w.name AS wallet_name
            FROM savings_goals g
            LEFT JOIN wallets w ON w.id = g.wallet_id
            ORDER BY g.status ASC, g.id DESC
            """
        ).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            target = item["target_amount"] or 1
            item["progress_percent"] = min(100.0, round((item["current_amount"] / target) * 100, 1))
            result.append(item)
        return result


@app.post("/api/goals", status_code=status.HTTP_201_CREATED)
def create_goal(body: GoalCreate, current_user: dict = Depends(require_permission("goals.create"))):
    now = now_str()
    goal_status = "completed" if body.current_amount >= body.target_amount else "active"
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO savings_goals (user_id, title, target_amount, current_amount, deadline, wallet_id, status, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (current_user["id"], body.title.strip(), body.target_amount, body.current_amount, (body.deadline or "").strip(), body.wallet_id, goal_status, (body.notes or "").strip(), now, now),
        )
        gid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "goal", f"Membuat target tabungan '{body.title}' (Rp {body.target_amount:,.0f})")
        return dict(conn.execute("SELECT * FROM savings_goals WHERE id = ?", (gid,)).fetchone())


@app.put("/api/goals/{goal_id}")
def update_goal(goal_id: int, body: GoalUpdate, current_user: dict = Depends(require_permission("goals.update"))):
    goal_status = "completed" if body.current_amount >= body.target_amount else body.status
    with get_db() as conn:
        if not conn.execute("SELECT id FROM savings_goals WHERE id = ?", (goal_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Target tabungan tidak ditemukan")
        conn.execute(
            """
            UPDATE savings_goals
            SET title = ?, target_amount = ?, current_amount = ?, deadline = ?, wallet_id = ?, status = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (body.title.strip(), body.target_amount, body.current_amount, (body.deadline or "").strip(), body.wallet_id, goal_status, (body.notes or "").strip(), now_str(), goal_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "goal", f"Memperbarui target tabungan #{goal_id} '{body.title}'")
        return dict(conn.execute("SELECT * FROM savings_goals WHERE id = ?", (goal_id,)).fetchone())


@app.post("/api/goals/{goal_id}/deposit")
def deposit_goal(goal_id: int, body: GoalDepositRequest, current_user: dict = Depends(require_permission("goals.update"))):
    with get_db() as conn:
        goal = conn.execute("SELECT * FROM savings_goals WHERE id = ?", (goal_id,)).fetchone()
        if not goal:
            raise HTTPException(status_code=404, detail="Target tabungan tidak ditemukan")
        new_amount = goal["current_amount"] + body.amount
        new_status = "completed" if new_amount >= goal["target_amount"] else "active"
        conn.execute(
            "UPDATE savings_goals SET current_amount = ?, status = ?, updated_at = ? WHERE id = ?",
            (new_amount, new_status, now_str(), goal_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "goal", f"Menambah setoran Rp {body.amount:,.0f} ke target '{goal['title']}'")
        return dict(conn.execute("SELECT * FROM savings_goals WHERE id = ?", (goal_id,)).fetchone())


@app.delete("/api/goals/{goal_id}")
def delete_goal(goal_id: int, current_user: dict = Depends(require_permission("goals.delete"))):
    with get_db() as conn:
        goal = conn.execute("SELECT * FROM savings_goals WHERE id = ?", (goal_id,)).fetchone()
        if not goal:
            raise HTTPException(status_code=404, detail="Target tabungan tidak ditemukan")
        conn.execute("DELETE FROM savings_goals WHERE id = ?", (goal_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "goal", f"Menghapus target tabungan '{goal['title']}'")
        return {"message": "Target tabungan berhasil dihapus"}


# ---------------------------------------------------------------------------
# REPORTS & CSV EXPORT
# ---------------------------------------------------------------------------


@app.get("/api/reports/summary")
def report_summary(month: Optional[str] = Query(default=None), current_user: dict = Depends(require_permission("reports.read"))):
    target_month = month or datetime.now().strftime("%Y-%m")
    with get_db() as conn:
        totals = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount ELSE 0 END), 0) AS total_income,
                COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount ELSE 0 END), 0) AS total_expense,
                COUNT(*) AS tx_count
            FROM transactions
            WHERE substr(tx_date, 1, 7) = ?
            """,
            (target_month,),
        ).fetchone()

        by_category = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.name AS category_name, c.type, c.color, COUNT(t.id) AS tx_count, COALESCE(SUM(t.amount), 0) AS total_amount
                FROM categories c
                LEFT JOIN transactions t ON t.category_id = c.id AND substr(t.tx_date, 1, 7) = ?
                GROUP BY c.id, c.name, c.type, c.color
                HAVING total_amount > 0
                ORDER BY total_amount DESC
                """,
                (target_month,),
            ).fetchall()
        ]

        by_wallet = [
            dict(r)
            for r in conn.execute(
                """
                SELECT w.name AS wallet_name, w.wallet_type, w.balance,
                       COALESCE(SUM(CASE WHEN t.tx_type = 'income' AND substr(t.tx_date, 1, 7) = ? THEN t.amount ELSE 0 END), 0) AS month_in,
                       COALESCE(SUM(CASE WHEN t.tx_type = 'expense' AND substr(t.tx_date, 1, 7) = ? THEN t.amount ELSE 0 END), 0) AS month_out
                FROM wallets w
                LEFT JOIN transactions t ON t.wallet_id = w.id
                GROUP BY w.id, w.name, w.wallet_type, w.balance
                ORDER BY w.balance DESC
                """,
                (target_month, target_month),
            ).fetchall()
        ]

        return {
            "month": target_month,
            "total_income": totals["total_income"],
            "total_expense": totals["total_expense"],
            "net_savings": totals["total_income"] - totals["total_expense"],
            "tx_count": totals["tx_count"],
            "by_category": by_category,
            "by_wallet": by_wallet,
        }


@app.get("/api/reports/export")
def export_transactions_csv(month: Optional[str] = Query(default=None), current_user: dict = Depends(require_permission("reports.export"))):
    with get_db() as conn:
        query = """
            SELECT t.id, t.tx_date, t.tx_type, c.name AS category, w.name AS wallet,
                   t.description, t.amount, t.notes, u.full_name AS recorded_by
            FROM transactions t
            JOIN categories c ON c.id = t.category_id
            JOIN wallets w ON w.id = t.wallet_id
            JOIN users u ON u.id = t.user_id
        """
        params = []
        if month:
            query += " WHERE substr(t.tx_date, 1, 7) = ?"
            params.append(month)
        query += " ORDER BY t.tx_date DESC, t.id DESC"
        rows = conn.execute(query, params).fetchall()
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "EXPORT", "report", f"Ekspor laporan CSV ({len(rows)} baris)")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Tanggal", "Jenis", "Kategori", "Dompet", "Deskripsi", "Nominal (IDR)", "Catatan", "Dicatat Oleh"])
    for r in rows:
        writer.writerow([r["id"], r["tx_date"], r["tx_type"], r["category"], r["wallet"], r["description"], r["amount"], r["notes"], r["recorded_by"]])

    output.seek(0)
    filename = f"laporan-keuangan-{month or 'semua'}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ---------------------------------------------------------------------------
# CRUD 5: RBAC (Roles & Permissions Matrix) + USERS MANAGEMENT
# ---------------------------------------------------------------------------


@app.get("/api/rbac/permissions")
def list_permissions(current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM permissions ORDER BY module ASC, id ASC").fetchall()
        return [dict(r) for r in rows]


@app.get("/api/rbac/roles")
def list_roles(current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        roles = [dict(r) for r in conn.execute("SELECT * FROM roles ORDER BY id ASC").fetchall()]
        for role in roles:
            perms = conn.execute(
                """
                SELECT p.code
                FROM role_permissions rp
                JOIN permissions p ON p.id = rp.permission_id
                WHERE rp.role_id = ?
                ORDER BY p.code
                """,
                (role["id"],),
            ).fetchall()
            role["permissions"] = [p["code"] for p in perms]
            role["user_count"] = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE role_id = ?", (role["id"],)).fetchone()["cnt"]
        return roles


@app.post("/api/rbac/roles", status_code=status.HTTP_201_CREATED)
def create_role(body: RoleCreate, current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        dup = conn.execute("SELECT id FROM roles WHERE LOWER(name) = ?", (body.name.lower(),)).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail="Kode role sudah digunakan")
        cur = conn.execute(
            "INSERT INTO roles (name, display_name, description, is_system, created_at) VALUES (?, ?, ?, 0, ?)",
            (body.name.lower(), body.display_name.strip(), body.description.strip(), now_str()),
        )
        rid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "role", f"Membuat role baru '{body.display_name}' ({body.name})")
        row = dict(conn.execute("SELECT * FROM roles WHERE id = ?", (rid,)).fetchone())
        row["permissions"] = []
        row["user_count"] = 0
        return row


@app.put("/api/rbac/roles/{role_id}")
def update_role(role_id: int, body: RoleUpdate, current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        role = conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()
        if not role:
            raise HTTPException(status_code=404, detail="Role tidak ditemukan")
        conn.execute(
            "UPDATE roles SET display_name = ?, description = ? WHERE id = ?",
            (body.display_name.strip(), body.description.strip(), role_id),
        )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "role", f"Memperbarui info role '{role['name']}'")
        return dict(conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone())


@app.delete("/api/rbac/roles/{role_id}")
def delete_role(role_id: int, current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        role = conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()
        if not role:
            raise HTTPException(status_code=404, detail="Role tidak ditemukan")
        if role["is_system"]:
            raise HTTPException(status_code=400, detail="Role bawaan sistem tidak dapat dihapus")
        user_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE role_id = ?", (role_id,)).fetchone()["cnt"]
        if user_cnt > 0:
            raise HTTPException(status_code=400, detail=f"Role masih digunakan oleh {user_cnt} pengguna")
        conn.execute("DELETE FROM roles WHERE id = ?", (role_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "role", f"Menghapus role '{role['name']}'")
        return {"message": "Role berhasil dihapus"}


@app.put("/api/rbac/roles/{role_id}/permissions")
def update_role_permissions(role_id: int, body: RolePermissionsUpdate, current_user: dict = Depends(require_permission("rbac.manage"))):
    with get_db() as conn:
        role = conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()
        if not role:
            raise HTTPException(status_code=404, detail="Role tidak ditemukan")

        perm_rows = conn.execute("SELECT id, code FROM permissions").fetchall()
        perm_by_code = {p["code"]: p["id"] for p in perm_rows}

        # Guard: keep rbac.manage on system admin role so admin never locks itself out
        codes = set(body.permission_codes)
        if role["name"] == "admin":
            codes.add("rbac.manage")
            codes.add("users.manage")

        conn.execute("DELETE FROM role_permissions WHERE role_id = ?", (role_id,))
        to_insert = [(role_id, perm_by_code[c]) for c in codes if c in perm_by_code]
        conn.executemany("INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)", to_insert)

        log_audit(
            conn,
            current_user["id"],
            current_user["email"],
            current_user["role_name"],
            "RBAC_UPDATE",
            "rbac",
            f"Memperbarui izin role '{role['display_name']}' ({len(to_insert)} permissions aktif)",
        )
        return {"role_id": role_id, "permissions": sorted([c for c in codes if c in perm_by_code])}


@app.get("/api/users")
def list_users(current_user: dict = Depends(require_permission("users.manage"))):
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.full_name, u.email, u.role_id, u.is_active, u.created_at,
                   r.name AS role_name, r.display_name AS role_display_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            ORDER BY u.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/users", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, current_user: dict = Depends(require_permission("users.manage"))):
    email = body.email.strip().lower()
    with get_db() as conn:
        if conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            raise HTTPException(status_code=400, detail="Email sudah digunakan")
        if not conn.execute("SELECT id FROM roles WHERE id = ?", (body.role_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Role tidak ditemukan")

        cur = conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role_id, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (body.full_name.strip(), email, hash_password(body.password), body.role_id, 1 if body.is_active else 0, now_str()),
        )
        uid = cur.lastrowid
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "CREATE", "user", f"Menambah pengguna '{email}'")
        row = conn.execute(
            """
            SELECT u.id, u.full_name, u.email, u.role_id, u.is_active, u.created_at,
                   r.name AS role_name, r.display_name AS role_display_name
            FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?
            """,
            (uid,),
        ).fetchone()
        return dict(row)


@app.put("/api/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, current_user: dict = Depends(require_permission("users.manage"))):
    email = body.email.strip().lower()
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
        dup = conn.execute("SELECT id FROM users WHERE LOWER(email) = ? AND id != ?", (email, user_id)).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail="Email sudah digunakan pengguna lain")
        if not conn.execute("SELECT id FROM roles WHERE id = ?", (body.role_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Role tidak ditemukan")

        if body.password and len(body.password.strip()) >= 6:
            conn.execute(
                "UPDATE users SET full_name = ?, email = ?, role_id = ?, is_active = ?, password_hash = ? WHERE id = ?",
                (body.full_name.strip(), email, body.role_id, 1 if body.is_active else 0, hash_password(body.password), user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET full_name = ?, email = ?, role_id = ?, is_active = ? WHERE id = ?",
                (body.full_name.strip(), email, body.role_id, 1 if body.is_active else 0, user_id),
            )
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "UPDATE", "user", f"Memperbarui pengguna '{email}' (role_id={body.role_id})")
        row = conn.execute(
            """
            SELECT u.id, u.full_name, u.email, u.role_id, u.is_active, u.created_at,
                   r.name AS role_name, r.display_name AS role_display_name
            FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?
            """,
            (user_id,),
        ).fetchone()
        return dict(row)


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, current_user: dict = Depends(require_permission("users.manage"))):
    if user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus akun yang sedang aktif login")
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
        tx_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM transactions WHERE user_id = ?", (user_id,)).fetchone()["cnt"]
        if tx_cnt > 0:
            raise HTTPException(status_code=400, detail="Pengguna masih memiliki riwayat transaksi; silakan nonaktifkan saja.")
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        log_audit(conn, current_user["id"], current_user["email"], current_user["role_name"], "DELETE", "user", f"Menghapus pengguna '{existing['email']}'")
        return {"message": "Pengguna berhasil dihapus"}


# ---------------------------------------------------------------------------
# AUDIT LOGS
# ---------------------------------------------------------------------------


@app.get("/api/audit-logs")
def list_audit_logs(limit: int = Query(default=60, le=200), current_user: dict = Depends(require_permission("audit.read"))):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
