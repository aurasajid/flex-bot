"""
Security utilities: password hashing (scrypt/pbkdf2), HMAC-signed session tokens,
CSRF protection, and brute-force login rate limiting.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Optional, Tuple


_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32

# In-memory rate limiter for admin login attempts: ip -> deque of failure timestamps
_login_failures: Dict[str, Deque[float]] = defaultdict(lambda: deque(maxlen=20))
_rate_limit_lock = Lock()
_MAX_LOGIN_FAILURES = 5
_LOCKOUT_WINDOW_SEC = 300


def hash_password(password: str) -> str:
    """Hash a plaintext password using salted scrypt."""
    if not password:
        raise ValueError("Password cannot be empty")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt or pbkdf2 hash."""
    if not password or not encoded_hash:
        return False
    try:
        parts = encoded_hash.split("$")
        if parts[0] == "scrypt" and len(parts) == 6:
            n = int(parts[1])
            r = int(parts[2])
            p = int(parts[3])
            salt = bytes.fromhex(parts[4])
            expected = bytes.fromhex(parts[5])
            derived = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt,
                n=n,
                r=r,
                p=p,
                dklen=len(expected),
            )
            return hmac.compare_digest(derived, expected)
        if parts[0] == "pbkdf2_sha256" and len(parts) == 4:
            iterations = int(parts[1])
            salt = bytes.fromhex(parts[2])
            expected = bytes.fromhex(parts[3])
            derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
            return hmac.compare_digest(derived, expected)
    except Exception:
        return False
    return False


# Cache a per-process scrypt hash when only plaintext ADMIN_PASSWORD is supplied in .env
_runtime_plain_hash_cache: Dict[str, str] = {}
_hash_cache_lock = Lock()


def verify_admin_credentials(
    input_username: str,
    input_password: str,
    expected_username: str,
    password_hash: str,
    plain_password: str,
) -> bool:
    """Constant-time verification of admin username and password."""
    if not input_username or not input_password or not expected_username:
        return False

    username_ok = hmac.compare_digest(
        input_username.strip().encode("utf-8"),
        expected_username.strip().encode("utf-8"),
    )
    if not username_ok:
        return False

    if password_hash:
        return verify_password(input_password, password_hash)

    if plain_password:
        with _hash_cache_lock:
            cached = _runtime_plain_hash_cache.get(plain_password)
            if not cached:
                cached = hash_password(plain_password)
                _runtime_plain_hash_cache.clear()
                _runtime_plain_hash_cache[plain_password] = cached
        return verify_password(input_password, cached)

    return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(username: str, secret_key: str, ttl_seconds: int = 43200) -> str:
    """Create an HMAC-SHA256 signed session cookie token."""
    now = int(time.time())
    payload = {
        "u": username,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_hex(12),
        "csrf": secrets.token_hex(16),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = _b64url_encode(raw)
    sig = hmac.new(secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).digest()
    return f"{b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str, secret_key: str) -> Optional[Dict[str, object]]:
    """Verify a signed session token and return its payload, or None if invalid/expired."""
    if not token or "." not in token or not secret_key:
        return None
    try:
        b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def check_login_rate_limit(client_ip: str) -> Tuple[bool, int]:
    """Return (allowed, retry_after_seconds) for login attempts from client_ip."""
    now = time.time()
    cutoff = now - _LOCKOUT_WINDOW_SEC
    with _rate_limit_lock:
        attempts = _login_failures[client_ip]
        while attempts and attempts[0] < cutoff:
            attempts.popleft()
        if len(attempts) >= _MAX_LOGIN_FAILURES:
            retry_after = max(1, int(attempts[0] + _LOCKOUT_WINDOW_SEC - now))
            return False, retry_after
        return True, 0


def record_login_failure(client_ip: str) -> None:
    with _rate_limit_lock:
        _login_failures[client_ip].append(time.time())


def clear_login_failures(client_ip: str) -> None:
    with _rate_limit_lock:
        _login_failures.pop(client_ip, None)
