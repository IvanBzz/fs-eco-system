"""Сервис резервного копирования (полного и инкрементального), проверки SHA-256 и восстановления."""

import json
import os
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import BACKUPS_DIR, is_path_allowed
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
                    if entry.is_symlink():
                        continue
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

    now = datetime.now()
    ts = now.strftime("%Y%m%d_%H%M%S")
    archive_name = f"backup_src{source.id}_{kind}_{ts}_{int(time.time() * 1000) % 1000}.zip"
    archive_path = BACKUPS_DIR / archive_name

    files = _collect_files(root)
    included_files = []
    manifest = {
        "source_id": source.id,
        "source_path": str(root),
        "kind": kind,
        "parent_backup_id": parent_backup.id if parent_backup else None,
        "created_at": now.isoformat(),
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
        created_at=now,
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


def verify_backup(
    db: Session,
    backup: Backup,
    user_id: Optional[int] = None,
    persist: bool = True,
) -> bool:
    """Проверяет целостность архива по сохранённому SHA-256."""
    p = Path(backup.path)
    if not p.exists():
        ok = False
    else:
        actual_sha = compute_sha256(p)
        ok = actual_sha == backup.checksum

    if persist:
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


def _build_restore_chain(db: Session, backup: Backup) -> list[Backup]:
    """Собирает упорядоченную цепочку восстановления от базовой full-копии до выбранной."""
    chain: list[Backup] = []
    visited: set[int] = set()
    cur: Optional[Backup] = backup
    while cur is not None and cur.id not in visited:
        chain.append(cur)
        visited.add(cur.id)
        if cur.kind == "full" or cur.parent_backup_id is None:
            break
        cur = db.query(Backup).filter(Backup.id == cur.parent_backup_id).first()
    chain.reverse()
    return chain


def _extract_archive_safe(archive_path: str, dest: Path) -> int:
    """Безопасно извлекает архив с защитой от Zip Slip через Path.is_relative_to и потоковым копированием."""
    dest_resolved = dest.resolve()
    extracted = 0
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            name = member.filename
            if name == "__fseco_manifest__.json" or member.is_dir():
                continue
            target_path = (dest_resolved / name).resolve()
            if not target_path.is_relative_to(dest_resolved):
                raise ValueError(f"Обнаружена попытка выхода за целевой каталог (Zip Slip): {name}")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src_f, open(target_path, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f, length=1024 * 1024)
            extracted += 1
    return extracted


def restore_backup(
    db: Session,
    backup: Backup,
    target_dir: Optional[str] = None,
    user_id: Optional[int] = None,
) -> dict:
    """Восстанавливает состояние источника по полной цепочке копий после проверки SHA-256."""
    chain = _build_restore_chain(db, backup)
    for item in chain:
        if not verify_backup(db, item, user_id=user_id, persist=True):
            raise ValueError(
                f"Контрольная сумма SHA-256 копии #{item.id} не совпадает — восстановление отменено."
            )

    src = db.query(Source).filter(Source.id == backup.source_id).first()
    dest = Path(target_dir.strip()) if (target_dir and target_dir.strip()) else Path(src.path)
    if not is_path_allowed(dest):
        raise PermissionError(f"Целевой каталог восстановления запрещён политикой безопасности: {dest}")
    dest.mkdir(parents=True, exist_ok=True)

    restored_count = 0
    for item in chain:
        restored_count += _extract_archive_safe(item.path, dest)

    log_action(
        db,
        user_id,
        "restore_backup",
        "backup",
        backup.id,
        f"Восстановлено {restored_count} файлов по цепочке из {len(chain)} копий в {dest}",
    )
    return {"restored_count": restored_count, "chain_length": len(chain), "target_dir": str(dest)}
