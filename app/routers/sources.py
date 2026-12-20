"""Роутер управления источниками данных (подключёнными каталогами)."""

from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import is_path_allowed
from app.database import get_db
from app.models import FSObject, Source, User
from app.security import get_current_user, require_admin
from app.services.audit import log_action
from app.services.inventory import scan_source

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("", response_class=HTMLResponse)
def sources_list(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sources = db.query(Source).order_by(Source.id.desc()).all()
    stats = {}
    for s in sources:
        cnt, total_sz = (
            db.query(func.count(FSObject.id), func.coalesce(func.sum(FSObject.size), 0))
            .filter(FSObject.source_id == s.id)
            .first()
        )
        stats[s.id] = {"count": cnt or 0, "size_mb": round((total_sz or 0) / (1024 * 1024), 2)}
    return request.app.state.templates.TemplateResponse(
        request,
        "sources.html",
        {"user": user, "sources": sources, "stats": stats, "msg": msg, "err": err},
    )


@router.post("/add")
def source_add(
    label: str = Form(...),
    path: str = Form(...),
    device_type: str = Form("SSD"),
    auto_scan: str = Form(""),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    clean_path = path.strip()
    p = Path(clean_path)
    if not p.exists() or not p.is_dir():
        return RedirectResponse(
            url=f"/sources?err=Каталог+не+найден:+{clean_path}",
            status_code=303,
        )
    if not is_path_allowed(p):
        return RedirectResponse(
            url="/sources?err=Доступ+к+указанному+каталогу+запрещён+политикой+безопасности",
            status_code=303,
        )
    src = Source(
        label=label.strip() or p.name,
        path=str(p.resolve()),
        device_type=device_type.strip() or "SSD",
        owner_id=user.id,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    log_action(db, user.id, "create_source", "source", src.id, f"Подключён каталог {src.path}")

    if auto_scan == "on":
        try:
            scan_source(db, src, user_id=user.id, compute_hashes=True)
        except Exception as exc:
            return RedirectResponse(url=f"/sources?err=Ошибка+сканирования:+{exc}", status_code=303)

    return RedirectResponse(url="/sources?msg=Источник+добавлен", status_code=303)


@router.post("/{source_id}/scan")
def source_scan(
    source_id: int,
    compute_hashes: str = Form("on"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        return RedirectResponse(url="/sources?err=Источник+не+найден", status_code=303)
    try:
        res = scan_source(db, src, user_id=user.id, compute_hashes=(compute_hashes == "on"))
        return RedirectResponse(
            url=f"/sources?msg=Просканировано+объектов:+{res['total_objects']}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/sources?err={exc}", status_code=303)


@router.post("/{source_id}/delete")
def source_delete(
    source_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if src:
        label = src.label
        db.delete(src)
        db.commit()
        log_action(db, user.id, "delete_source", "source", source_id, f"Удалён источник {label}")
    return RedirectResponse(url="/sources?msg=Источник+удалён", status_code=303)
