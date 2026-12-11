import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Callable

from fastapi import Depends, HTTPException, Request, status

from app.database import get_db

SECRET_KEY = os.environ.get("APP_SECRET_KEY", "dompetku-uas-zulkifli-secret-2026")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored salt$digest hash."""
    try:
        salt, digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(candidate, digest)


def create_access_token(user_id: int, email: str) -> str:
    """Create a signed HMAC-SHA256 bearer token."""
    payload = {
        "uid": user_id,
        "email": email,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(SECRET_KEY.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def decode_access_token(token: str) -> dict:
    """Verify and decode a signed bearer token."""
    try:
        b64, sig = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token tidak valid") from exc

    expected_sig = hmac.new(SECRET_KEY.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Signature token tidak valid")

    padded = b64 + "=" * (-len(b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Payload token rusak") from exc

    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sesi telah berakhir, silakan login ulang")

    return payload


def extract_token(request: Request) -> str:
    """Extract bearer token from Authorization header or query parameter."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    token_param = request.query_params.get("token", "").strip()
    if token_param:
        return token_param
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Autentikasi diperlukan")


def get_current_user(request: Request) -> dict:
    """Load the authenticated user, their role, and live RBAC permissions from DB."""
    token = extract_token(request)
    payload = decode_access_token(token)
    user_id = payload.get("uid")

    with get_db() as conn:
        user_row = conn.execute(
            """
            SELECT u.id, u.full_name, u.email, u.role_id, u.is_active, u.created_at,
                   r.name AS role_name, r.display_name AS role_display_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.id = ?
            """,
            (user_id,),
        ).fetchone()

        if not user_row:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Pengguna tidak ditemukan")
        if not user_row["is_active"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Akun pengguna dinonaktifkan")

        perm_rows = conn.execute(
            """
            SELECT p.code
            FROM role_permissions rp
            JOIN permissions p ON p.id = rp.permission_id
            WHERE rp.role_id = ?
            ORDER BY p.code
            """,
            (user_row["role_id"],),
        ).fetchall()

        user = dict(user_row)
        user["permissions"] = [row["code"] for row in perm_rows]
        return user


def require_permission(permission_code: str) -> Callable:
    """FastAPI dependency enforcing RBAC permission on an endpoint."""

    def dependency(current_user: dict = Depends(get_current_user)) -> dict:
        if permission_code not in current_user["permissions"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Akses ditolak (RBAC): Role '{current_user['role_display_name']}' tidak memiliki izin '{permission_code}'.",
            )
        return current_user

    return dependency
