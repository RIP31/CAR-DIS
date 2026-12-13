from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_user
from app.core.pagination import Page, pagination, set_pagination_headers
from app.core.rate_limit import check_identifier_limit, rate_limit
from app.core.session import clear_session_cookies, set_session_cookies
from app.models.user import User, UserRole
from app.schemas.auth import (
    AdminUserCreate,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    MessageResponse,
    ResetPasswordRequest,
    RoleUpdate,
    Token,
    UserCreate,
    UserLogin,
    UserResponse,
    VerifyEmailRequest,
)
from app.services.account_service import AccountService
from app.services.auth_service import AuthService

RESET_REQUESTED = "If an account exists for that email, a password reset link has been sent."
VERIFICATION_SENT = "If your email still needs verifying, a new link has been sent."


router = APIRouter(prefix="/api/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/api/admin/users", tags=["Admin - Users"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("register", "rate_limit_register"))],
)
def register_user(payload: UserCreate, db: Session = Depends(get_db)) -> UserResponse:
    # Never accept a privileged role from a public request.
    if payload.role is not None and payload.role != UserRole.USER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration cannot assign privileged roles",
        )
    try:
        user = AuthService(db).register_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    AccountService(db).send_verification(user)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=Token,
    dependencies=[Depends(rate_limit("login", "rate_limit_login"))],
)
def login_user(payload: UserLogin, response: Response, db: Session = Depends(get_db)) -> Token:
    # Per-account limit as well as per-IP, so one account cannot be brute
    # forced from many addresses.
    check_identifier_limit("login-account", payload.email, "rate_limit_login")
    try:
        token = AuthService(db).login_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    # Browsers use the HttpOnly cookie; the body token remains for API clients.
    set_session_cookies(response, token.access_token)
    response.headers["Cache-Control"] = "no-store"
    return token


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_user() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    return response


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("password-reset", "rate_limit_password_reset"))],
)
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> MessageResponse:
    # Same answer whether or not the account exists (no account enumeration).
    check_identifier_limit("password-reset-account", payload.email, "rate_limit_password_reset")
    AccountService(db).request_password_reset(payload.email)
    return MessageResponse(detail=RESET_REQUESTED)


@router.post(
    "/password/reset",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("password-reset-confirm", "rate_limit_password_reset"))],
)
def reset_password(payload: ResetPasswordRequest, response: Response, db: Session = Depends(get_db)) -> MessageResponse:
    AccountService(db).reset_password(payload.token, payload.new_password)
    clear_session_cookies(response)
    return MessageResponse(detail="Your password has been reset. Please sign in.")


@router.post("/password/change", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MessageResponse:
    user = AccountService(db).change_password(current_user, payload.current_password, payload.new_password)
    # Other sessions are revoked by token_version; keep this browser signed in.
    set_session_cookies(response, AuthService(db).issue_token(user).access_token)
    return MessageResponse(detail="Password changed.")


@router.post(
    "/verify-email",
    response_model=UserResponse,
    dependencies=[Depends(rate_limit("verify-email", "rate_limit_password_reset"))],
)
def verify_email(payload: VerifyEmailRequest, db: Session = Depends(get_db)) -> UserResponse:
    return UserResponse.model_validate(AccountService(db).verify_email(payload.token))


@router.post(
    "/verify-email/resend",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def resend_verification(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> MessageResponse:
    check_identifier_limit("verify-resend", current_user.id, "rate_limit_password_reset")
    AccountService(db).send_verification(current_user)
    return MessageResponse(detail=VERIFICATION_SENT)


@router.get("/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.get("/admin-only")
def admin_only(current_admin: User = Depends(get_current_admin)) -> dict[str, str]:
    return {"status": "admin access granted"}


# --------------------------------------------------------------------------
# Administrator-only user management
# --------------------------------------------------------------------------
@admin_router.get("", response_model=list[UserResponse])
def list_users(
    response: Response,
    search: str | None = None,
    page: Page = Depends(pagination(default_limit=50, max_limit=200)),
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> list[UserResponse]:
    users, total = AuthService(db).repository.list_users(
        offset=page.offset, limit=page.limit, search=search
    )
    set_pagination_headers(response, total=total, page=page)
    return [UserResponse.model_validate(u) for u in users]


@admin_router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminUserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> UserResponse:
    try:
        user = AuthService(db).create_user_as_admin(payload, email_verified=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return UserResponse.model_validate(user)


@admin_router.patch("/{user_id}/role", response_model=UserResponse)
def change_user_role(
    user_id: str,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> UserResponse:
    user = AuthService(db).change_role(actor=admin, user_id=user_id, role=payload.role)
    return UserResponse.model_validate(user)
