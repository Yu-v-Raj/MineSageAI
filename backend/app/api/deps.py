from __future__ import annotations

import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.models import EvaluationRun, Project, User, UserRole
from app.database.session import get_db

bearer = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    token = creds.credentials if creds else request.query_params.get("access_token")  # SSE (EventSource) can't set headers
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = decode_access_token(token)
        user = db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or not found")
    return user


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(r.value for r in roles)}")
        return user

    return dep


require_reviewer = require_roles(UserRole.admin, UserRole.reviewer)
require_admin = require_roles(UserRole.admin)


def get_project_for_user(db: Session, project_id: uuid.UUID, user: User) -> Project:
    project = db.get(Project, project_id)
    if project is None or (user.role != UserRole.admin and project.owner_id != user.id):
        # 404 rather than 403 so project existence is not leaked across tenants.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project


def get_run_for_user(db: Session, run_id: uuid.UUID, user: User) -> EvaluationRun:
    run = db.get(EvaluationRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation not found")
    get_project_for_user(db, run.project_id, user)
    return run


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
