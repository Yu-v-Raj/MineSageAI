from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, require_admin
from app.core.security import create_access_token, hash_password, verify_password
from app.database.models import User, UserRole
from app.database.session import get_db
from app.schemas.api import CreateUserRequest, LoginRequest, RegisterRequest, TokenOut, UserOut
from app.services import audit_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenOut:
    user = db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash) or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenOut(access_token=create_access_token(str(user.id), user.role.value), user=UserOut.model_validate(user))


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    """Self-registration creates an analyst. The very first account on an empty system becomes admin."""
    if db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    first = db.execute(select(func.count()).select_from(User)).scalar_one() == 0
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password),
                role=UserRole.admin if first else UserRole.analyst)
    db.add(user)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="user.register", entity_type="user", entity_id=user.id,
                         after={"email": user.email, "role": user.role.value}, ip=client_ip(request))
    db.commit()
    return TokenOut(access_token=create_access_token(str(user.id), user.role.value), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[User]:
    return list(db.execute(select(User).order_by(User.created_at)).scalars())


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: CreateUserRequest, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> User:
    try:
        role = UserRole(body.role)
    except ValueError:
        raise HTTPException(422, "role must be admin, reviewer or analyst") from None
    if db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password), role=role)
    db.add(user)
    db.flush()
    audit_service.record(db, actor_id=admin.id, action="user.create", entity_type="user", entity_id=user.id,
                         after={"email": user.email, "role": role.value}, ip=client_ip(request))
    db.commit()
    return user
