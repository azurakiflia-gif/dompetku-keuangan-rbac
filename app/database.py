import hashlib
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "finance.db"
DB_PATH = Path(os.environ.get("DB_PATH", str(DEFAULT_DB_PATH)))


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _seed_hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


@contextmanager
def get_db():
    """Open a SQLite connection with row_factory and foreign keys enabled."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def log_audit(conn: sqlite3.Connection, user_id: int | None, user_email: str, role_name: str, action: str, resource: str, detail: str) -> None:
    """Insert an audit trail entry inside an existing DB transaction."""
    conn.execute(
        """
        INSERT INTO audit_logs (user_id, user_email, role_name, action, resource, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, user_email, role_name, action, resource, detail, _now_iso()),
    )


def init_db() -> None:
    """Create all tables if missing and seed initial RBAC + demo finance data once."""
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS roles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                description TEXT NOT NULL,
                is_system INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS permissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                module TEXT NOT NULL,
                description TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS role_permissions (
                role_id INTEGER NOT NULL,
                permission_id INTEGER NOT NULL,
                PRIMARY KEY (role_id, permission_id),
                FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
                FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role_id INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY (role_id) REFERENCES roles(id)
            );

            CREATE TABLE IF NOT EXISTS wallets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                wallet_type TEXT NOT NULL,
                account_number TEXT DEFAULT '',
                balance REAL NOT NULL DEFAULT 0,
                color TEXT NOT NULL DEFAULT '#2563eb',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT 'tag',
                color TEXT NOT NULL DEFAULT '#6366f1',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                wallet_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                tx_type TEXT NOT NULL,
                amount REAL NOT NULL,
                tx_date TEXT NOT NULL,
                description TEXT NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (wallet_id) REFERENCES wallets(id),
                FOREIGN KEY (category_id) REFERENCES categories(id)
            );

            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                month TEXT NOT NULL,
                limit_amount REAL NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(category_id, month),
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (category_id) REFERENCES categories(id)
            );

            CREATE TABLE IF NOT EXISTS savings_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                target_amount REAL NOT NULL,
                current_amount REAL NOT NULL DEFAULT 0,
                deadline TEXT DEFAULT '',
                wallet_id INTEGER,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (wallet_id) REFERENCES wallets(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                user_email TEXT NOT NULL,
                role_name TEXT NOT NULL,
                action TEXT NOT NULL,
                resource TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );
            """
        )

        existing_roles = conn.execute("SELECT COUNT(*) AS cnt FROM roles").fetchone()["cnt"]
        if existing_roles > 0:
            return

        now = _now_iso()

        # 1. Seed Permissions
        permissions_seed = [
            ("transactions.create", "Transaksi", "Membuat transaksi pemasukan atau pengeluaran baru"),
            ("transactions.read", "Transaksi", "Melihat daftar dan detail transaksi keuangan"),
            ("transactions.update", "Transaksi", "Mengubah data transaksi yang sudah tercatat"),
            ("transactions.delete", "Transaksi", "Menghapus data transaksi keuangan"),
            ("wallets.create", "Dompet & Rekening", "Menambah dompet atau rekening baru"),
            ("wallets.read", "Dompet & Rekening", "Melihat daftar dompet dan saldo"),
            ("wallets.update", "Dompet & Rekening", "Mengubah detail atau saldo dompet"),
            ("wallets.delete", "Dompet & Rekening", "Menghapus dompet yang tidak digunakan"),
            ("budgets.create", "Kategori & Anggaran", "Menambah kategori atau anggaran bulanan"),
            ("budgets.read", "Kategori & Anggaran", "Melihat kategori dan realisasi anggaran"),
            ("budgets.update", "Kategori & Anggaran", "Mengubah kategori atau batas anggaran"),
            ("budgets.delete", "Kategori & Anggaran", "Menghapus kategori atau anggaran"),
            ("goals.create", "Target Tabungan", "Membuat target tabungan baru"),
            ("goals.read", "Target Tabungan", "Melihat daftar dan progres target tabungan"),
            ("goals.update", "Target Tabungan", "Mengubah target atau menambah setoran tabungan"),
            ("goals.delete", "Target Tabungan", "Menghapus target tabungan"),
            ("reports.read", "Laporan", "Melihat ringkasan laporan dan grafik arus kas"),
            ("reports.export", "Laporan", "Mengekspor laporan keuangan ke format CSV"),
            ("users.manage", "Pengguna & RBAC", "Mengelola akun pengguna (CRUD User)"),
            ("rbac.manage", "Pengguna & RBAC", "Mengelola role dan matriks izin RBAC"),
            ("audit.read", "Audit Log", "Melihat riwayat log aktivitas sistem"),
        ]
        conn.executemany(
            "INSERT INTO permissions (code, module, description) VALUES (?, ?, ?)",
            permissions_seed,
        )

        perm_map = {
            row["code"]: row["id"]
            for row in conn.execute("SELECT id, code FROM permissions").fetchall()
        }

        # 2. Seed Roles (3 Roles)
        roles_seed = [
            ("admin", "Administrator", "Akses penuh mengelola seluruh modul keuangan, pengguna, RBAC, dan audit log.", 1, now),
            ("member", "Pemilik Keuangan", "Akses penuh operasional keuangan pribadi (transaksi, dompet, anggaran, target tabungan) tanpa manajemen RBAC.", 1, now),
            ("auditor", "Auditor Keuangan", "Akses hanya-baca (Read-Only) untuk pemeriksaan data keuangan, ekspor laporan, dan audit log.", 1, now),
        ]
        conn.executemany(
            "INSERT INTO roles (name, display_name, description, is_system, created_at) VALUES (?, ?, ?, ?, ?)",
            roles_seed,
        )

        role_map = {
            row["name"]: row["id"]
            for row in conn.execute("SELECT id, name FROM roles").fetchall()
        }

        # 3. Seed Role Permissions
        admin_perms = list(perm_map.keys())
        member_perms = [
            "transactions.create", "transactions.read", "transactions.update", "transactions.delete",
            "wallets.create", "wallets.read", "wallets.update", "wallets.delete",
            "budgets.create", "budgets.read", "budgets.update", "budgets.delete",
            "goals.create", "goals.read", "goals.update", "goals.delete",
            "reports.read", "reports.export",
        ]
        auditor_perms = [
            "transactions.read",
            "wallets.read",
            "budgets.read",
            "goals.read",
            "reports.read",
            "reports.export",
            "audit.read",
        ]

        rp_rows = []
        for code in admin_perms:
            rp_rows.append((role_map["admin"], perm_map[code]))
        for code in member_perms:
            rp_rows.append((role_map["member"], perm_map[code]))
        for code in auditor_perms:
            rp_rows.append((role_map["auditor"], perm_map[code]))
        conn.executemany("INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)", rp_rows)

        # 4. Seed Demo Users (3 Accounts matching 3 Roles)
        users_seed = [
            ("Admin Sistem", "admin@dompetku.id", _seed_hash_password("Admin123!"), role_map["admin"], 1, now),
            ("Zulkifli", "zulkifli@dompetku.id", _seed_hash_password("Member123!"), role_map["member"], 1, now),
            ("Auditor Konsultan", "auditor@dompetku.id", _seed_hash_password("Auditor123!"), role_map["auditor"], 1, now),
        ]
        conn.executemany(
            "INSERT INTO users (full_name, email, password_hash, role_id, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            users_seed,
        )
        member_id = conn.execute("SELECT id FROM users WHERE email = 'zulkifli@dompetku.id'").fetchone()["id"]
        admin_id = conn.execute("SELECT id FROM users WHERE email = 'admin@dompetku.id'").fetchone()["id"]

        # 5. Seed Wallets
        wallets_seed = [
            (member_id, "Bank BCA Utama", "bank", "5210-8834-11", 14750000, "#2563eb", now, now),
            (member_id, "Dompet Tunai", "cash", "Cash Harian", 1350000, "#059669", now, now),
            (member_id, "GoPay & QRIS", "ewallet", "0812-9000-4412", 2150000, "#0891b2", now, now),
            (member_id, "Rekening Dana Darurat", "investment", "Mandiri-9901", 25000000, "#7c3aed", now, now),
        ]
        conn.executemany(
            "INSERT INTO wallets (user_id, name, wallet_type, account_number, balance, color, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            wallets_seed,
        )
        wallets = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM wallets").fetchall()}

        # 6. Seed Categories
        categories_seed = [
            ("Gaji Bulanan", "income", "briefcase", "#10b981", now),
            ("Proyek Freelance", "income", "laptop", "#06b6d4", now),
            ("Bonus & Dividen", "income", "trending-up", "#8b5cf6", now),
            ("Makanan & Minuman", "expense", "utensils", "#f59e0b", now),
            ("Transportasi", "expense", "car", "#3b82f6", now),
            ("Tagihan & Utilitas", "expense", "zap", "#ef4444", now),
            ("Pendidikan & Buku", "expense", "book", "#6366f1", now),
            ("Hiburan & Belanja", "expense", "shopping-bag", "#ec4899", now),
        ]
        conn.executemany(
            "INSERT INTO categories (name, type, icon, color, created_at) VALUES (?, ?, ?, ?, ?)",
            categories_seed,
        )
        cats = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM categories").fetchall()}

        # 7. Seed Realistic Transactions across current month and previous month
        today = datetime.now()
        cur_month = today.strftime("%Y-%m")
        prev_month_dt = (today.replace(day=1) - timedelta(days=1))
        prev_month = prev_month_dt.strftime("%Y-%m")

        def d_cur(day: int) -> str:
            safe_day = min(day, max(today.day, 1)) if day > 2 else day
            return f"{cur_month}-{safe_day:02d}"

        def d_prev(day: int) -> str:
            return f"{prev_month}-{min(day, 28):02d}"

        tx_seed = [
            # Previous month
            (member_id, wallets["Bank BCA Utama"], cats["Gaji Bulanan"], "income", 9500000, d_prev(25), "Gaji Pokok Bulan Lalu", "Transfer payroll perusahaan", now, now),
            (member_id, wallets["Bank BCA Utama"], cats["Tagihan & Utilitas"], "expense", 1450000, d_prev(26), "Listrik, Air & Internet Fiber", "Tagihan bulanan rutin", now, now),
            (member_id, wallets["GoPay & QRIS"], cats["Makanan & Minuman"], "expense", 1850000, d_prev(20), "Konsumsi & Makan Siang", "Akumulasi makan harian", now, now),
            (member_id, wallets["Dompet Tunai"], cats["Transportasi"], "expense", 650000, d_prev(18), "BBM & Parkir", "Operasional kendaraan", now, now),
            (member_id, wallets["Rekening Dana Darurat"], cats["Bonus & Dividen"], "income", 2200000, d_prev(27), "Imbal Hasil Reksa Dana", "Dividen kuartalan", now, now),
            # Current month
            (member_id, wallets["Bank BCA Utama"], cats["Gaji Bulanan"], "income", 9500000, f"{cur_month}-01", "Gaji Bulanan Utama", "Gaji bersih masuk ke BCA", now, now),
            (member_id, wallets["Bank BCA Utama"], cats["Proyek Freelance"], "income", 3250000, f"{cur_month}-04", "Pembuatan Sistem Web Klien", "Termin pelunasan proyek", now, now),
            (member_id, wallets["Bank BCA Utama"], cats["Tagihan & Utilitas"], "expense", 1380000, f"{cur_month}-03", "Tagihan Listrik, WiFi & Kos", "Pembayaran otomatis via m-BCA", now, now),
            (member_id, wallets["GoPay & QRIS"], cats["Makanan & Minuman"], "expense", 420000, f"{cur_month}-05", "Belanja Bahan Makanan Mingguan", "Supermarket & kebutuhan dapur", now, now),
            (member_id, wallets["Dompet Tunai"], cats["Transportasi"], "expense", 275000, f"{cur_month}-06", "Isi Bensin & Tol", "Perjalanan ke kampus & kantor", now, now),
            (member_id, wallets["Bank BCA Utama"], cats["Pendidikan & Buku"], "expense", 540000, f"{cur_month}-07", "Buku Referensi Arsitektur Sistem", "Pembelian buku kuliah semester akhir", now, now),
            (member_id, wallets["GoPay & QRIS"], cats["Makanan & Minuman"], "expense", 185000, f"{cur_month}-09", "Kopi & Makan Malam Tim", "Diskusi tugas kelompok", now, now),
            (member_id, wallets["GoPay & QRIS"], cats["Hiburan & Belanja"], "expense", 350000, f"{cur_month}-10", "Langganan Cloud & Streaming", "Paket bulanan produktivitas", now, now),
        ]
        conn.executemany(
            """
            INSERT INTO transactions (user_id, wallet_id, category_id, tx_type, amount, tx_date, description, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            tx_seed,
        )

        # 8. Seed Budgets for current month
        budgets_seed = [
            (member_id, cats["Makanan & Minuman"], cur_month, 2000000, "Batas makan harian & kafe", now, now),
            (member_id, cats["Transportasi"], cur_month, 800000, "BBM, tol, dan ojek online", now, now),
            (member_id, cats["Tagihan & Utilitas"], cur_month, 1500000, "Listrik, air, dan internet", now, now),
            (member_id, cats["Hiburan & Belanja"], cur_month, 750000, "Langganan digital & hiburan", now, now),
        ]
        conn.executemany(
            """
            INSERT INTO budgets (user_id, category_id, month, limit_amount, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            budgets_seed,
        )

        # 9. Seed Savings Goals
        goals_seed = [
            (member_id, "Dana Darurat 12 Bulan", 36000000, 25000000, "2027-06-30", wallets["Rekening Dana Darurat"], "active", "Prioritas keamanan finansial keluarga", now, now),
            (member_id, "Upgrade Laptop Kerja", 18000000, 11500000, "2027-03-15", wallets["Bank BCA Utama"], "active", "Untuk kebutuhan development dan riset", now, now),
            (member_id, "Tabungan Wisuda & Sertifikasi", 5000000, 5000000, "2026-12-20", wallets["Bank BCA Utama"], "completed", "Target sudah terpenuhi 100%", now, now),
        ]
        conn.executemany(
            """
            INSERT INTO savings_goals (user_id, title, target_amount, current_amount, deadline, wallet_id, status, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            goals_seed,
        )

        # 10. Seed initial Audit Logs
        log_audit(conn, admin_id, "admin@dompetku.id", "admin", "SYSTEM_INIT", "rbac", "Inisialisasi 3 role default, 21 permission RBAC, dan data keuangan demo")
        log_audit(conn, member_id, "zulkifli@dompetku.id", "member", "CREATE", "transaction", "Pencatatan transaksi awal bulan berjalan")
