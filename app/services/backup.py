"""Сервис резервного копирования (полного и инкрементального), проверки SHA-256 и восстановления."""

import json
import os
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import BACKUPS_DIR
from app.models import Backup, Source
from app.services.audit import log_action
from app.services.inventory import compute_sha256


def _collect_files(root: Path) -> list[Path]:
    result = []
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                    else:
                        result.append(Path(entry.path))
        except OSError:
            continue
    return result


def create_backup(
    db: Session,
    source: Source,
    kind: str = "full",
    user_id: Optional[int] = None,
) -> Backup:
    """Создаёт полную или инкрементальную резервную копию каталога и фиксирует SHA-256."""
    if kind not in ("full", "incremental"):
        raise ValueError("Тип копии должен быть 'full' или 'incremental'")
    root = Path(source.path)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Каталог источника не найден: {source.path}")

    parent_backup = None
    since_ts = 0.0
    if kind == "incremental":
        parent_backup = (
            db.query(Backup)
            .filter(Backup.source_id == source.id)
            .order_by(Backup.created_at.desc())
            .first()
        )
        if parent_backup:
            since_ts = parent_backup.created_at.timestamp()
        else:
            kind = "full"  # Первая копия всегда полная

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    archive_name = f"backup_src{source.id}_{kind}_{ts}_{int(time.time() * 1000) % 1000}.zip"
    archive_path = BACKUPS_DIR / archive_name

    files = _collect_files(root)
    included_files = []
    manifest = {
        "source_id": source.id,
        "source_path": str(root),
        "kind": kind,
        "created_at": datetime.utcnow().isoformat(),
        "files": [],
    }

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in files:
            try:
                st = fpath.stat()
                if kind == "incremental" and st.st_mtime <= since_ts:
                    continue
                rel = fpath.relative_to(root).as_posix()
                zf.write(fpath, arcname=rel)
                included_files.append(rel)
                manifest["files"].append({"rel": rel, "size": st.st_size, "mtime": st.st_mtime})
            except OSError:
                continue
        zf.writestr("__fseco_manifest__.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    checksum = compute_sha256(archive_path) or ""
    size_bytes = archive_path.stat().st_size

    backup = Backup(
        source_id=source.id,
        kind=kind,
        path=str(archive_path.resolve()),
        checksum=checksum,
        size_bytes=size_bytes,
        files_count=len(included_files),
        verified=True,
        parent_backup_id=parent_backup.id if parent_backup else None,
    )
    db.add(backup)
    db.commit()
    db.refresh(backup)

    log_action(
        db,
        user_id,
        "create_backup",
        "backup",
        backup.id,
        f"Создана {kind}-копия источника {source.label}: файлов={len(included_files)}, SHA-256={checksum[:12]}",
    )
    return backup


def verify_backup(db: Session, backup: Backup, user_id: Optional[int] = None) -> bool:
    """Проверяет целостность архива по сохранённому SHA-256."""
    p = Path(backup.path)
    if not p.exists():
        backup.verified = False
        db.commit()
        return False
    actual_sha = compute_sha256(p)
    ok = actual_sha == backup.checksum
    backup.verified = ok
    db.commit()
    log_action(
        db,
        user_id,
        "verify_backup",
        "backup",
        backup.id,
        f"Проверка целостности копии #{backup.id}: {'OK' if ok else 'ПОВРЕЖДЕНА'}",
    )
    return ok


def restore_backup(
    db: Session,
    backup: Backup,
    target_dir: Optional[str] = None,
    user_id: Optional[int] = None,
) -> dict:
    """Восстанавливает файлы из резервной копии после обязательной проверки SHA-256."""
    if not verify_backup(db, backup, user_id=user_id):
        raise ValueError("Контрольная сумма SHA-256 не совпадает — восстановление отменено.")

    src = db.query(Source).filter(Source.id == backup.source_id).first()
    dest = Path(target_dir.strip()) if (target_dir and target_dir.strip()) else Path(src.path)
    dest.mkdir(parents=True, exist_ok=True)

    restored_count = 0
    with zipfile.ZipFile(backup.path, "r") as zf:
        for member in zf.namelist():
            if member == "__fseco_manifest__.json":
                continue
            # Защита от path traversal (Zip Slip)
            target_path = (dest / member).resolve()
            if not str(target_path).startswith(str(dest.resolve())):
                continue
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src_f, open(target_path, "wb") as dst_f:
                dst_f.write(src_f.read())
            restored_count += 1

    log_action(
        db,
        user_id,
        "restore_backup",
        "backup",
        backup.id,
        f"Восстановлено {restored_count} файлов из копии #{backup.id} в {dest}",
    )
    return {"restored_count": restored_count, "target_dir": str(dest)}
