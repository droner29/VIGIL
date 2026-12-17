"""Cryptographic primitives: AES-256-GCM secret vault & Argon2id/bcrypt password hashing."""

from __future__ import annotations

import base64
import hashlib
import os
from typing import Tuple

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.config.settings import get_settings

_ARGON2 = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


def _derive_aes256_key(raw_master: str | None = None) -> bytes:
    settings = get_settings()
    secret = (raw_master or settings.credential_key or settings.jwt_secret).encode("utf-8")
    return hashlib.sha256(secret).digest()  # 32 bytes -> AES-256


def encrypt_secret(plaintext: str, aad: str = "", master_key: str | None = None) -> Tuple[str, str]:
    """Encrypt plaintext using AES-256-GCM. Returns (ciphertext_b64, nonce_b64)."""
    if not plaintext:
        return "", ""
    key = _derive_aes256_key(master_key)
    nonce = os.urandom(12)
    aes = AESGCM(key)
    ct = aes.encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8") if aad else None)
    return base64.b64encode(ct).decode("ascii"), base64.b64encode(nonce).decode("ascii")


def decrypt_secret(ciphertext_b64: str, nonce_b64: str, aad: str = "", master_key: str | None = None) -> str:
    """Decrypt AES-256-GCM ciphertext back to plaintext."""
    if not ciphertext_b64 or not nonce_b64:
        return ""
    key = _derive_aes256_key(master_key)
    aes = AESGCM(key)
    ct = base64.b64decode(ciphertext_b64.encode("ascii"))
    nonce = base64.b64decode(nonce_b64.encode("ascii"))
    pt = aes.decrypt(nonce, ct, aad.encode("utf-8") if aad else None)
    return pt.decode("utf-8")


def mask_api_key(api_key: str) -> str:
    clean = (api_key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return f"{clean[:2]}••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def hash_password_argon2(password: str) -> str:
    return _ARGON2.hash(password)


def verify_password_any(password: str, password_hash: str) -> bool:
    """Verify Argon2id hashes as well as legacy bcrypt hashes seamlessly."""
    if not password_hash:
        return False
    if password_hash.startswith("$argon2"):
        try:
            return _ARGON2.verify(password_hash, password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False

