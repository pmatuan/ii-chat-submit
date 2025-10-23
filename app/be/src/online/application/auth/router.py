from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status

from .dependencies import get_current_user
from .repository import (
    UserAlreadyExistsError,
    UserNotFoundError,
    create_user,
    get_user_by_email,
    get_user_by_id,
)
from .schemas import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenPair,
    UserPublic,
)
from .security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_public(user: Dict[str, Any]) -> UserPublic:
    return UserPublic(
        id=user["_id"],
        email=user["email"],
        full_name=user.get("full_name"),
        created_at=user["created_at"],
    )


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest) -> AuthResponse:
    existing_user = get_user_by_email(payload.email)
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already registered",
        )

    try:
        user = create_user(
            email=payload.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name,
        )
    except UserAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already registered",
        ) from exc

    access_token = create_access_token(user["_id"])
    refresh_token = create_refresh_token(user["_id"])

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_to_user_public(user),
    )


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest) -> AuthResponse:
    user = get_user_by_email(payload.email)
    if user is None or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    access_token = create_access_token(user["_id"])
    refresh_token = create_refresh_token(user["_id"])

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_to_user_public(user),
    )


@router.post("/refresh", response_model=TokenPair)
async def refresh_token(payload: RefreshRequest) -> TokenPair:
    token_payload = decode_token(payload.refresh_token, expected_type="refresh")
    user_id = token_payload["sub"]

    try:
        user = get_user_by_id(user_id)
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        ) from exc

    access_token = create_access_token(user["_id"])
    refresh_token = create_refresh_token(user["_id"])

    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.get("/me", response_model=UserPublic)
async def read_current_user(current_user: Dict[str, Any] = Depends(get_current_user)) -> UserPublic:
    return _to_user_public(current_user)
