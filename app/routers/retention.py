"""Роутер управления жизненным циклом данных (политики retention)."""

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import RetentionRule, Source, User
from app.security import get_current_user, require_admin
from app.services.audit import log_action
from app.services.retention import apply_retention_rule, find_retention_candidates

router = APIRouter(prefix="/retention", tags=["retention"])


@router.get("", response_class=HTMLResponse)
def retention_page(
    request: Request,
    source_id: Optional[int] = None,
    msg: str = "",
    err: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rules = db.query(RetentionRule).order_by(RetentionRule.id.desc()).all()
    sources = db.query(Source).order_by(Source.label.asc()).all()
    candidates_map = {}
    for r in rules:
        cands = find_retention_candidates(db, r, source_id=source_id)
        candidates_map[r.id] = {
            "count": len(cands),
            "size_mb": round(sum(c.size for c in cands) / (1024 * 1024), 2),
        }
    return request.app.state.templates.TemplateResponse(
        request,
        "retention.html",
        {
            "user": user,
            "rules": rules,
            "sources": sources,
            "source_id": source_id,
            "candidates_map": candidates_map,
            "msg": msg,
            "err": err,
        },
    )


@router.post("/add")
def retention_add(
    name: str = Form(...),
    extension_pattern: str = Form("*"),
    max_inactive_days: int = Form(180),
    action: str = Form("archive"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if action not in ("archive", "delete"):
        return RedirectResponse(url="/retention?err=Некорректное+действие", status_code=303)
    rule = RetentionRule(
        name=name.strip() or "Правило хранения",
        extension_pattern=extension_pattern.strip() or "*",
        max_inactive_days=max(1, max_inactive_days),
        action=action,
        enabled=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    log_action(db, user.id, "create_retention_rule", "retention_rule", rule.id, f"Создано правило '{rule.name}'")
    return RedirectResponse(url="/retention?msg=Правило+создано", status_code=303)


@router.post("/{rule_id}/apply")
def retention_apply(
    rule_id: int,
    source_id: str = Form(""),
    confirm: str = Form(""),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rule = db.query(RetentionRule).filter(RetentionRule.id == rule_id).first()
    if not rule:
        return RedirectResponse(url="/retention?err=Правило+не+найдено", status_code=303)
    parsed_source_id = int(source_id) if source_id.strip().isdigit() else None
    try:
        res = apply_retention_rule(
            db,
            rule,
            source_id=parsed_source_id,
            confirmed=(confirm == "yes"),
            user_id=user.id,
        )
        qs = f"?source_id={parsed_source_id}&" if parsed_source_id else "?"
        return RedirectResponse(
            url=f"/retention{qs}msg=Обработано:+{res['processed']},+ошибок:+{res['failed']}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/retention?err={exc}", status_code=303)
