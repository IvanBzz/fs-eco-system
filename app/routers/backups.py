"""Роутер резервного копирования, проверки целостности и восстановления."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Backup, Source, User
from app.security import get_current_user, require_admin
from app.services.backup import create_backup, restore_backup, verify_backup

router = APIRouter(prefix="/backups", tags=["backups"])


@router.get("", response_class=HTMLResponse)
def backups_page(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sources = db.query(Source).order_by(Source.label.asc()).all()
    backups = db.query(Backup).order_by(Backup.created_at.desc()).all()
    src_map = {s.id: s for s in sources}
    return request.app.state.templates.TemplateResponse(
        request,
        "backups.html",
        {
            "user": user,
            "sources": sources,
            "backups": backups,
            "src_map": src_map,
            "msg": msg,
            "err": err,
        },
    )


@router.post("/create")
def backup_create_route(
    source_id: int = Form(...),
    kind: str = Form("full"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        return RedirectResponse(url="/backups?err=Источник+не+найден", status_code=303)
    try:
        b = create_backup(db, src, kind=kind, user_id=user.id)
        return RedirectResponse(
            url=f"/backups?msg=Копия+#{b.id}+({b.kind})+создана,+файлов:+{b.files_count}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/backups?err={exc}", status_code=303)


@router.post("/{backup_id}/verify")
def backup_verify_route(
    backup_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = db.query(Backup).filter(Backup.id == backup_id).first()
    if not b:
        return RedirectResponse(url="/backups?err=Копия+не+найдена", status_code=303)
    # Аудитор может проверить целостность без модификации БД
    ok = verify_backup(db, b, user_id=user.id, persist=(user.role == "admin"))
    if ok:
        return RedirectResponse(url=f"/backups?msg=Копия+#{b.id}:+SHA-256+подтверждён", status_code=303)
    return RedirectResponse(url=f"/backups?err=Копия+#{b.id}:+целостность+нарушена!", status_code=303)


@router.post("/{backup_id}/restore")
def backup_restore_route(
    backup_id: int,
    target_dir: str = Form(""),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    b = db.query(Backup).filter(Backup.id == backup_id).first()
    if not b:
        return RedirectResponse(url="/backups?err=Копия+не+найдена", status_code=303)
    try:
        res = restore_backup(db, b, target_dir=target_dir, user_id=user.id)
        return RedirectResponse(
            url=f"/backups?msg=Восстановлено+файлов:+{res['restored_count']}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/backups?err={exc}", status_code=303)
