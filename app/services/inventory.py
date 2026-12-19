"""Сервис инвентаризации каталогов ФС с помощью os.scandir и SHA-256."""

import getpass
import hashlib
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.models import FSObject, Source
from app.services.audit import log_action

HASH_CHUNK_SIZE = 1024 * 1024  # 1 МБ


def compute_sha256(file_path: Path, max_bytes: Optional[int] = None) -> Optional[str]:
    h = hashlib.sha256()
    read_total = 0
    try:
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(HASH_CHUNK_SIZE)
                if not chunk:
                    break
                h.update(chunk)
                read_total += len(chunk)
                if max_bytes and read_total >= max_bytes:
                    break
        return h.hexdigest()
    except OSError:
        return None


def _get_owner_name(path: Path) -> str:
    try:
        import pwd  # POSIX

        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except Exception:
        return getpass.getuser()


def _scan_dir_recursive(root_path: Path):
    stack = [root_path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    yield entry
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
        except OSError:
            continue


def scan_source(
    db: Session,
    source: Source,
    user_id: Optional[int] = None,
    compute_hashes: bool = True,
    max_objects: int = 200_000,
) -> dict:
    """Инвентаризирует подключённый каталог и сохраняет метаданные объектов в БД."""
    root = Path(source.path)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Каталог не найден: {source.path}")

    # Удаляем старые метаданные перед повторным сканированием
    db.query(FSObject).filter(FSObject.source_id == source.id).delete()
    db.commit()

    owner_default = _get_owner_name(root)
    files_count = 0
    dirs_count = 0
    total_size = 0
    batch: list[FSObject] = []

    for entry in _scan_dir_recursive(root):
        if files_count + dirs_count >= max_objects:
            break
        try:
            st = entry.stat(follow_symlinks=False)
            is_dir = entry.is_dir(follow_symlinks=False)
            obj_type = "dir" if is_dir else "file"
            size = 0 if is_dir else st.st_size
            sha = compute_sha256(Path(entry.path)) if (compute_hashes and not is_dir) else None

            obj = FSObject(
                source_id=source.id,
                path=entry.path,
                name=entry.name,
                type=obj_type,
                size=size,
                owner=owner_default,
                created_at=datetime.fromtimestamp(st.st_ctime),
                modified_at=datetime.fromtimestamp(st.st_mtime),
                accessed_at=datetime.fromtimestamp(st.st_atime),
                sha256=sha,
                archived=False,
            )
            batch.append(obj)
            if is_dir:
                dirs_count += 1
            else:
                files_count += 1
                total_size += size

            if len(batch) >= 1000:
                db.bulk_save_objects(batch)
                db.commit()
                batch.clear()
        except OSError:
            continue

    if batch:
        db.bulk_save_objects(batch)
        db.commit()

    source.scanned_at = datetime.utcnow()
    db.commit()

    log_action(
        db,
        user_id,
        "scan_source",
        "source",
        source.id,
        f"Инвентаризация {source.label}: файлов={files_count}, каталогов={dirs_count}, байт={total_size}",
    )

    return {
        "files_count": files_count,
        "dirs_count": dirs_count,
        "total_objects": files_count + dirs_count,
        "total_size": total_size,
    }
