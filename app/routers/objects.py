"""Роутер CRUD, поиска и сортировки объектов файловой системы."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FSObject, Source, User
from app.security import get_current_user, require_admin
from app.services.audit import log_action

router = APIRouter(prefix="/objects", tags=["objects"])


@router.get("", response_class=HTMLResponse)
def objects_list(
    request: Request,
    source_id: str = "",
    q: str = "",
    obj_type: str = "",
    min_size: str = "",
    sort_by: str = "name",
    order: str = "asc",
    page: int = 1,
    msg: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parsed_source_id = int(source_id) if source_id.strip().isdigit() else None
    parsed_min_size = int(min_size) if min_size.strip().isdigit() else None

    query = db.query(FSObject)
    if parsed_source_id is not None:
        query = query.filter(FSObject.source_id == parsed_source_id)
    if q.strip():
        like_pat = f"%{q.strip()}%"
        query = query.filter(
            (FSObject.name.ilike(like_pat))
            | (FSObject.path.ilike(like_pat))
            | (FSObject.owner.ilike(like_pat))
            | (FSObject.sha256.ilike(like_pat))
        )
    if obj_type in ("file", "dir"):
        query = query.filter(FSObject.type == obj_type)
    if parsed_min_size is not None and parsed_min_size > 0:
        query = query.filter(FSObject.size >= parsed_min_size)

    sort_col_map = {
        "name": FSObject.name,
        "size": FSObject.size,
        "modified_at": FSObject.modified_at,
        "accessed_at": FSObject.accessed_at,
        "type": FSObject.type,
    }
    sort_col = sort_col_map.get(sort_by, FSObject.name)
    query = query.order_by(sort_col.desc() if order == "desc" else sort_col.asc())

    total = query.count()
    per_page = 50
    page = max(1, page)
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    sources = db.query(Source).order_by(Source.label.asc()).all()

    return request.app.state.templates.TemplateResponse(
        request,
        "objects.html",
        {
            "user": user,
            "items": items,
            "sources": sources,
            "total": total,
            "page": page,
            "total_pages": max(1, (total + per_page - 1) // per_page),
            "source_id": parsed_source_id,
            "q": q,
            "obj_type": obj_type,
            "min_size": parsed_min_size if parsed_min_size is not None else "",
            "sort_by": sort_by,
            "order": order,
            "msg": msg,
        },
    )


@router.post("/add")
def object_add(
    source_id: int = Form(...),
    name: str = Form(...),
    path: str = Form(...),
    obj_type: str = Form("file"),
    size: int = Form(0),
    owner: str = Form("admin"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    now = datetime.utcnow()
    obj = FSObject(
        source_id=source_id,
        name=name.strip(),
        path=path.strip(),
        type=obj_type if obj_type in ("file", "dir") else "file",
        size=max(0, size),
        owner=owner.strip() or user.username,
        created_at=now,
        modified_at=now,
        accessed_at=now,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    log_action(db, user.id, "create_object", "fs_object", obj.id, f"Добавлен объект {obj.name}")
    return RedirectResponse(url=f"/objects?source_id={source_id}&msg=Объект+добавлен", status_code=303)


@router.post("/{object_id}/edit")
def object_edit(
    object_id: int,
    name: str = Form(...),
    owner: str = Form(""),
    size: int = Form(0),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    obj = db.query(FSObject).filter(FSObject.id == object_id).first()
    if obj:
        old_name = obj.name
        obj.name = name.strip() or obj.name
        obj.owner = owner.strip() or obj.owner
        obj.size = max(0, size)
        obj.modified_at = datetime.utcnow()
        db.commit()
        log_action(
            db,
            user.id,
            "update_object",
            "fs_object",
            obj.id,
            f"Изменён объект {old_name} -> {obj.name}, size={obj.size}",
        )
    return RedirectResponse(url="/objects?msg=Объект+обновлён", status_code=303)


@router.post("/{object_id}/delete")
def object_delete(
    object_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    obj = db.query(FSObject).filter(FSObject.id == object_id).first()
    if obj:
        name = obj.name
        db.delete(obj)
        db.commit()
        log_action(db, user.id, "delete_object", "fs_object", object_id, f"Удалена запись объекта {name}")
    return RedirectResponse(url="/objects?msg=Объект+удалён", status_code=303)
