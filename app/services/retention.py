"""Управление жизненным циклом данных (retention): правила, архивирование и подтверждённое удаление."""

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import ARCHIVE_DIR
from app.models import FSObject, RetentionRule, Source
from app.services.audit import log_action


def _matches_pattern(filename: str, pattern: str) -> bool:
    pat = (pattern or "*").strip()
    if pat == "*" or not pat:
        return True
    exts = [e.strip().lower() for e in pat.split(",") if e.strip()]
    low = filename.lower()
    return any(low.endswith(e) for e in exts)


def _belongs_to_source(obj_path: Path, source_root: Path) -> bool:
    try:
        return obj_path.resolve().is_relative_to(source_root.resolve())
    except OSError:
        return False


def find_retention_candidates(
    db: Session,
    rule: RetentionRule,
    source_id: Optional[int] = None,
) -> list[FSObject]:
    if not rule.enabled:
        return []
    cutoff = datetime.now() - timedelta(days=max(1, rule.max_inactive_days))
    q = db.query(FSObject).filter(FSObject.type == "file", FSObject.archived == False)  # noqa: E712
    if source_id:
        q = q.filter(FSObject.source_id == source_id)
    candidates = []
    for obj in q.all():
        ref_dt = obj.accessed_at or obj.modified_at or obj.created_at
        if ref_dt and ref_dt < cutoff and _matches_pattern(obj.name, rule.extension_pattern):
            candidates.append(obj)
    return candidates


def apply_retention_rule(
    db: Session,
    rule: RetentionRule,
    source_id: Optional[int] = None,
    confirmed: bool = False,
    user_id: Optional[int] = None,
) -> dict:
    """Применяет правило retention: переводит файлы в архив или безопасно удаляет после подтверждения."""
    if not rule.enabled:
        raise ValueError("Правило хранения отключено.")
    if rule.action == "delete" and not confirmed:
        raise ValueError("Удаление данных требует явного подтверждения уполномоченного пользователя.")

    sources_map = {s.id: Path(s.path) for s in db.query(Source).all()}
    candidates = find_retention_candidates(db, rule, source_id=source_id)
    processed = 0
    failed = 0
    freed_bytes = 0

    for obj in candidates:
        p = Path(obj.path)
        src_root = sources_map.get(obj.source_id)
        # Защита: не трогаем файлы за пределами каталога источника или симлинки
        if src_root and p.exists() and (p.is_symlink() or not _belongs_to_source(p, src_root)):
            failed += 1
            continue

        if rule.action == "archive":
            if p.exists() and p.is_file():
                dst = ARCHIVE_DIR / f"src{obj.source_id}_{obj.id}_{obj.name}"
                try:
                    shutil.move(str(p), str(dst))
                    obj.path = str(dst.resolve())
                except OSError:
                    failed += 1
                    continue
            obj.archived = True
            processed += 1
            freed_bytes += obj.size
        elif rule.action == "delete":
            if p.exists() and p.is_file():
                try:
                    p.unlink()
                except OSError:
                    failed += 1
                    continue
            freed_bytes += obj.size
            db.delete(obj)
            processed += 1

    db.commit()
    log_action(
        db,
        user_id,
        f"retention_{rule.action}",
        "retention_rule",
        rule.id,
        f"Правило '{rule.name}' (source_id={source_id}): обработано={processed}, ошибок={failed}, высвобождено={freed_bytes} Б",
    )
    return {"processed": processed, "failed": failed, "freed_bytes": freed_bytes}
