import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config.settings import get_settings
from backend.database.models import Strategy, User, UserSession
from backend.database.repositories import UserRepository
from backend.database.session import get_db
from backend.security.crypto import hash_password_argon2, verify_password_any

bearer_scheme = HTTPBearer(auto_error=False)
SESSION_COOKIE_NAME = "vigil_session"


def hash_password(password: str) -> str:
    return hash_password_argon2(password)


def verify_password(password: str, password_hash: str) -> bool:
    return verify_password_any(password, password_hash)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user: User) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def issue_session_cookie(
    response: Response,
    db: Session,
    user: User,
    request: Optional[Request] = None,
) -> str:
    """Create a revocable HttpOnly session cookie backed by the `sessions` table."""
    settings = get_settings()
    raw_session_token = secrets.token_urlsafe(36)
    csrf_token = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    ua = (request.headers.get("user-agent", "")[:250] if request else "")
    sess = UserSession(
        user_id=user.id,
        token_hash=_hash_token(raw_session_token),
        csrf_token=csrf_token,
        user_agent=ua,
        expires_at=expires_at,
    )
    db.add(sess)
    db.commit()

    is_secure = bool(settings.cookie_secure or settings.env.lower() == "production")
    samesite_policy = (settings.cookie_samesite or ("none" if is_secure else "lax")).lower()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_session_token,
        httponly=True,
        secure=is_secure,
        samesite=samesite_policy,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return csrf_token


def revoke_session_cookie(
    response: Response,
    db: Session,
    session_token: Optional[str],
) -> None:
    if session_token:
        rec = db.query(UserSession).filter(UserSession.token_hash == _hash_token(session_token)).first()
        if rec and rec.revoked_at is None:
            rec.revoked_at = datetime.now(timezone.utc)
            db.commit()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    vigil_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> User:
    settings = get_settings()
    user_id: Optional[str] = None

    if credentials is not None and credentials.credentials:
        try:
            payload = jwt.decode(
                credentials.credentials,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
            )
            user_id = payload.get("sub")
        except jwt.PyJWTError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")
    elif vigil_session:
        rec = db.query(UserSession).filter(UserSession.token_hash == _hash_token(vigil_session)).first()
        if not rec or rec.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked.")
        exp = rec.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired.")
        user_id = rec.user_id
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )

    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication payload.")

    user = UserRepository(db).get_by_id(user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account inactive or not found.")
    return user


def assert_strategy_access(strategy: Optional[Strategy], user: User) -> Strategy:
    if not strategy:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    if strategy.owner_id != user.id and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this strategy.")
    return strategy
