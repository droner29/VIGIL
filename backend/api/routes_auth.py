from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.api.auth import (
    SESSION_COOKIE_NAME,
    create_access_token,
    get_current_user,
    hash_password,
    issue_session_cookie,
    revoke_session_cookie,
    verify_password,
)
from backend.config.settings import get_settings
from backend.database.repositories import GovernanceRepository, UserRepository
from backend.database.schemas import TokenResponse, UserLogin, UserOut, UserRegister
from backend.database.session import get_db
from backend.security.rate_limit import login_rate_limiter

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
compat_auth_router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _client_key(request: Request, suffix: str = "") -> str:
    host = request.client.host if request.client else "unknown"
    return f"{host}:{suffix.lower()}"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@compat_auth_router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, request: Request, response: Response, db: Session = Depends(get_db)):
    login_rate_limiter.check_and_record(_client_key(request, payload.email))
    repo = UserRepository(db)
    if repo.get_by_email(payload.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")
    user = repo.create(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role="risk_manager",
    )
    GovernanceRepository(db).record_audit(
        event_type="USER_REGISTERED",
        user_id=user.id,
        details={"email": user.email, "role": user.role},
    )
    token = create_access_token(user)
    if request.url.path.startswith("/api/auth"):
        issue_session_cookie(response, db, user, request=request)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
@compat_auth_router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    rl_key = _client_key(request, payload.email)
    login_rate_limiter.check_and_record(rl_key)
    repo = UserRepository(db)
    user = repo.get_by_email(payload.email)
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
    login_rate_limiter.reset(rl_key)
    token = create_access_token(user)
    if request.url.path.startswith("/api/auth"):
        issue_session_cookie(response, db, user, request=request)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/logout")
@compat_auth_router.post("/logout")
def logout(
    response: Response,
    vigil_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    revoke_session_cookie(response, db, vigil_session)
    return {"logged_out": True}


@router.post("/demo", response_model=TokenResponse)
@compat_auth_router.post("/demo", response_model=TokenResponse)
def demo_login(request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.enable_demo_login or settings.env.lower() == "production":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo login is disabled in this environment.")

    repo = UserRepository(db)
    demo_email = "demo.risk@vigil.local"
    user = repo.get_by_email(demo_email)
    if not user:
        user = repo.create(
            email=demo_email,
            full_name="Arjun Mehta (Demo Risk Officer)",
            password_hash=hash_password("VigilDemo#2026"),
            role="risk_manager",
        )
    token = create_access_token(user)
    if request.url.path.startswith("/api/auth"):
        issue_session_cookie(response, db, user, request=request)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
@compat_auth_router.get("/me", response_model=UserOut)
def get_me(current_user=Depends(get_current_user)):
    return UserOut.model_validate(current_user)
