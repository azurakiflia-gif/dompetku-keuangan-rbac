# DompetKu — Sistem Informasi Keuangan Pribadi & RBAC

Aplikasi web manajemen keuangan pribadi dengan arsitektur **FastAPI + SQLite + Vanilla JS** yang dilengkapi:
- **Multi-CRUD Lengkap (5 Modul)**: Transaksi Keuangan, Dompet & Rekening, Kategori & Anggaran Bulanan, Target Tabungan, serta Pengguna & Role RBAC.
- **3 Role Default + Custom Role**: `Administrator`, `Pemilik Keuangan (Member)`, dan `Auditor Keuangan (Read-Only)`.
- **Pengelolaan RBAC Dinamis**: Matriks permission granular yang langsung diberlakukan di sisi server (API) dan antarmuka pengguna (UI).
- **Audit Log & Ekspor CSV**: Pencatatan otomatis setiap aktivitas dan ekspor laporan bulanan.

## Akun Demo
| Role | Email | Password | Hak Akses |
|---|---|---|---|
| Administrator | `admin@dompetku.id` | `Admin123!` | Akses penuh + Manajemen Pengguna & Matriks RBAC + Audit Log |
| Pemilik Keuangan | `zulkifli@dompetku.id` | `Member123!` | CRUD Transaksi, Dompet, Kategori & Anggaran, Target Tabungan, Laporan |
| Auditor Keuangan | `auditor@dompetku.id` | `Auditor123!` | Hanya-baca (Read-Only), Laporan & Ekspor CSV, Audit Log |

## Menjalankan Secara Lokal
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Buka `http://localhost:8000`.
