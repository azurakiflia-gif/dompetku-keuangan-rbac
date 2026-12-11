import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

# Isolate DB into a temporary file before importing app
TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(TEMP_DIR.name) / "test_finance.db")

from app.main import app  # noqa: E402


def login_token(client: TestClient, email: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def run_all_tests() -> None:
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        # 2. Login 3 demo roles
        admin_auth = login_token(client, "admin@dompetku.id", "Admin123!")
        member_auth = login_token(client, "zulkifli@dompetku.id", "Member123!")
        auditor_auth = login_token(client, "auditor@dompetku.id", "Auditor123!")

        h_admin = {"Authorization": f"Bearer {admin_auth['access_token']}"}
        h_member = {"Authorization": f"Bearer {member_auth['access_token']}"}
        h_auditor = {"Authorization": f"Bearer {auditor_auth['access_token']}"}

        # 3. Verify RBAC separation across the 3 roles
        assert client.get("/api/rbac/roles", headers=h_admin).status_code == 200
        assert client.get("/api/rbac/roles", headers=h_member).status_code == 403
        assert client.get("/api/rbac/roles", headers=h_auditor).status_code == 403
        assert client.get("/api/audit-logs", headers=h_auditor).status_code == 200
        assert client.get("/api/audit-logs", headers=h_member).status_code == 403

        # Auditor is strictly read-only on financial CRUDs
        assert client.post(
            "/api/wallets",
            headers=h_auditor,
            json={"name": "Test", "wallet_type": "cash", "balance": 1000},
        ).status_code == 403
        assert client.post(
            "/api/transactions",
            headers=h_auditor,
            json={
                "wallet_id": 1,
                "category_id": 1,
                "tx_type": "expense",
                "amount": 5000,
                "tx_date": "2026-12-11",
                "description": "Blocked",
            },
        ).status_code == 403

        # 4. CRUD 1: Wallets (Member)
        w_create = client.post(
            "/api/wallets",
            headers=h_member,
            json={"name": "Dompet Uji", "wallet_type": "ewallet", "account_number": "0899", "balance": 500000, "color": "#111827"},
        )
        assert w_create.status_code == 201
        wid = w_create.json()["id"]
        assert client.get("/api/wallets", headers=h_member).status_code == 200
        w_upd = client.put(
            f"/api/wallets/{wid}",
            headers=h_member,
            json={"name": "Dompet Uji Edited", "wallet_type": "bank", "account_number": "1234", "balance": 750000, "color": "#2563eb"},
        )
        assert w_upd.status_code == 200
        assert w_upd.json()["balance"] == 750000

        # 5. CRUD 2: Transactions + Atomic Wallet Balance Check (Member)
        tx_create = client.post(
            "/api/transactions",
            headers=h_member,
            json={
                "wallet_id": wid,
                "category_id": 4,
                "tx_type": "expense",
                "amount": 150000,
                "tx_date": "2026-12-11",
                "description": "Makan Uji",
                "notes": "Test note",
            },
        )
        assert tx_create.status_code == 201
        tx_id = tx_create.json()["id"]
        wallets_now = {w["id"]: w["balance"] for w in client.get("/api/wallets", headers=h_member).json()}
        assert wallets_now[wid] == 600000

        tx_upd = client.put(
            f"/api/transactions/{tx_id}",
            headers=h_member,
            json={
                "wallet_id": wid,
                "category_id": 1,
                "tx_type": "income",
                "amount": 250000,
                "tx_date": "2026-12-11",
                "description": "Bonus Uji",
                "notes": "Updated",
            },
        )
        assert tx_upd.status_code == 200
        wallets_now = {w["id"]: w["balance"] for w in client.get("/api/wallets", headers=h_member).json()}
        assert wallets_now[wid] == 1000000

        assert client.delete(f"/api/transactions/{tx_id}", headers=h_member).status_code == 200
        wallets_now = {w["id"]: w["balance"] for w in client.get("/api/wallets", headers=h_member).json()}
        assert wallets_now[wid] == 750000
        assert client.delete(f"/api/wallets/{wid}", headers=h_member).status_code == 200

        # 6. CRUD 3: Categories & Budgets (Member)
        cat_res = client.post(
            "/api/categories",
            headers=h_member,
            json={"name": "Kesehatan Uji", "type": "expense", "color": "#14b8a6"},
        )
        assert cat_res.status_code == 201
        cid = cat_res.json()["id"]
        b_res = client.post(
            "/api/budgets",
            headers=h_member,
            json={"category_id": cid, "month": "2026-12", "limit_amount": 1000000, "notes": "Uji"},
        )
        assert b_res.status_code == 201
        bid = b_res.json()["id"]
        assert client.put(
            f"/api/budgets/{bid}",
            headers=h_member,
            json={"category_id": cid, "month": "2026-12", "limit_amount": 1200000, "notes": "Uji edit"},
        ).status_code == 200
        assert client.delete(f"/api/budgets/{bid}", headers=h_member).status_code == 200
        assert client.delete(f"/api/categories/{cid}", headers=h_member).status_code == 200

        # 7. CRUD 4: Savings Goals (Member)
        g_res = client.post(
            "/api/goals",
            headers=h_member,
            json={"title": "Target Uji", "target_amount": 2000000, "current_amount": 500000, "deadline": "2027-01-01"},
        )
        assert g_res.status_code == 201
        gid = g_res.json()["id"]
        dep_res = client.post(f"/api/goals/{gid}/deposit", headers=h_member, json={"amount": 1500000})
        assert dep_res.status_code == 200
        assert dep_res.json()["status"] == "completed"
        assert client.delete(f"/api/goals/{gid}", headers=h_member).status_code == 200

        # 8. CRUD 5: Custom Role + Dynamic RBAC Matrix + User CRUD (Admin)
        role_res = client.post(
            "/api/rbac/roles",
            headers=h_admin,
            json={"name": "staf_kas", "display_name": "Staf Kas", "description": "Pengelola kas"},
        )
        assert role_res.status_code == 201
        rid = role_res.json()["id"]

        perm_upd = client.put(
            f"/api/rbac/roles/{rid}/permissions",
            headers=h_admin,
            json={"permission_codes": ["transactions.read", "transactions.create"]},
        )
        assert perm_upd.status_code == 200

        u_res = client.post(
            "/api/users",
            headers=h_admin,
            json={"full_name": "Staf Uji", "email": "staf@dompetku.id", "password": "Password123!", "role_id": rid, "is_active": True},
        )
        assert u_res.status_code == 201
        uid = u_res.json()["id"]

        staf_auth = login_token(client, "staf@dompetku.id", "Password123!")
        h_staf = {"Authorization": f"Bearer {staf_auth['access_token']}"}
        assert client.get("/api/transactions", headers=h_staf).status_code == 200
        assert client.get("/api/wallets", headers=h_staf).status_code == 403

        # Cleanup user and custom role
        assert client.delete(f"/api/users/{uid}", headers=h_admin).status_code == 200
        assert client.delete(f"/api/rbac/roles/{rid}", headers=h_admin).status_code == 200

        # 9. CSV Export
        csv_res = client.get("/api/reports/export", headers=h_auditor)
        assert csv_res.status_code == 200
        assert "Nominal (IDR)" in csv_res.text

    print("ALL_TESTS_PASSED")


if __name__ == "__main__":
    run_all_tests()
