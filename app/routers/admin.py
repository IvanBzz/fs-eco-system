"""Роутер администрирования пользователей и просмотра журнала аудита."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, User
from app.security import get_current_user, require_admin
from app.services.audit import log_action

router = APIRouter(tags=["admin"])


@router.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    action: str = "",
    object_type: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog).order_by(AuditLog.timestamp.desc())
    if action:
        q = q.filter(AuditLog.action == action)
    if object_type:
        q = q.filter(AuditLog.object_type == object_type)
    logs = q.limit(200).all()
    users_map = {u.id: u.username for u in db.query(User).all()}
    return request.app.state.templates.TemplateResponse(
        request,
        "audit.html",
        {
            "user": user,
            "logs": logs,
            "users_map": users_map,
            "filter_action": action,
            "filter_object_type": object_type,
        },
    )


@router.get("/admin/users", response_class=HTMLResponse)
def users_page(
    request: Request,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
    return request.app.state.templates.TemplateResponse(
        request,
        "users.html",
        {"user": user, "users": users},
    )


@router.post("/admin/users/{target_id}/role")
def change_user_role(
    target_id: int,
    role: str = Form(...),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if role not in ("admin", "auditor"):
        return RedirectResponse(url="/admin/users?err=invalid_role", status_code=303)
    target = db.query(User).filter(User.id == target_id).first()
    if target and target.id != user.id:
        old_role = target.role
        target.role = role
        db.commit()
        log_action(
            db,
            user.id,
            "change_role",
            "user",
            target.id,
            f"Смена роли {target.username}: {old_role} -> {role}",
        )
    return RedirectResponse(url="/admin/users", status_code=303)
