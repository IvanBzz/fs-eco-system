"""Поиск избыточности: полные дубликаты (SHA-256), версии файлов и «тёмные данные»."""

import re
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import DEFAULT_DARK_DAYS
from app.models import FSObject

VERSION_RE = re.compile(
    r"(?:[_\-\s]+(?:v\d+|ver\d+|rev\d+|final|copy|backup|old|new)|\s*\(\d+\))$",
    re.IGNORECASE,
)


def normalize_version_stem(filename: str) -> str:
    if "." in filename:
        stem, ext = filename.rsplit(".", 1)
    else:
        stem, ext = filename, ""
    cleaned = VERSION_RE.sub("", stem).strip().lower()
    return f"{cleaned}.{ext.lower()}" if ext else cleaned


def analyze_redundancy(db: Session, source_id: int, dark_days: int = DEFAULT_DARK_DAYS) -> dict:
    """Находит дубликаты, версионные группы и «тёмные данные» для указанного источника."""
    files = (
        db.query(FSObject)
        .filter(FSObject.source_id == source_id, FSObject.type == "file", FSObject.archived == False)  # noqa: E712
        .all()
    )

    total_files = len(files)
    total_bytes = sum(f.size for f in files)

    # 1. Полные дубликаты по SHA-256
    by_hash: dict[str, list[FSObject]] = defaultdict(list)
    for f in files:
        if f.sha256 and f.size > 0:
            by_hash[f.sha256].append(f)

    duplicate_groups = []
    dup_excess_bytes = 0
    dup_excess_count = 0
    for sha, grp in by_hash.items():
        if len(grp) > 1:
            # Оставляем самую свежую копию как эталон, более старые считаем избыточными
            grp_sorted = sorted(grp, key=lambda x: (x.modified_at or datetime.min), reverse=True)
            reclaimable = sum(x.size for x in grp_sorted[1:])
            dup_excess_bytes += reclaimable
            dup_excess_count += len(grp_sorted) - 1
            duplicate_groups.append(
                {
                    "sha256": sha[:12],
                    "count": len(grp_sorted),
                    "size_each": grp_sorted[0].size,
                    "reclaimable_bytes": reclaimable,
                    "files": grp_sorted,
                }
            )
    duplicate_groups.sort(key=lambda g: g["reclaimable_bytes"], reverse=True)

    # 2. Версии одного объекта (похожие имена в одном каталоге/источнике)
    by_stem: dict[str, list[FSObject]] = defaultdict(list)
    for f in files:
        norm = normalize_version_stem(f.name)
        by_stem[norm].append(f)

    version_groups = []
    for norm, grp in by_stem.items():
        unique_names = {x.name for x in grp}
        if len(grp) > 1 and len(unique_names) > 1:
            grp_sorted = sorted(grp, key=lambda x: (x.modified_at or datetime.min), reverse=True)
            reclaimable = sum(x.size for x in grp_sorted[1:])
            version_groups.append(
                {
                    "base_name": norm,
                    "count": len(grp_sorted),
                    "reclaimable_bytes": reclaimable,
                    "files": grp_sorted,
                }
            )
    version_groups.sort(key=lambda g: g["reclaimable_bytes"], reverse=True)

    # 3. «Тёмные данные» (без обращений дольше dark_days)
    now = datetime.now()
    cutoff = now - timedelta(days=max(1, dark_days))
    dark_files = []
    dark_bytes = 0
    dark_ids: set[int] = set()
    ages_days = []
    for f in files:
        ref_dt = f.accessed_at or f.modified_at or f.created_at
        if ref_dt:
            age = max(0.0, (now - ref_dt).total_seconds() / 86400.0)
            ages_days.append(age)
            if ref_dt < cutoff:
                dark_files.append(f)
                dark_bytes += f.size
                dark_ids.add(f.id)

    avg_age_days = round(sum(ages_days) / len(ages_days), 1) if ages_days else 0.0
    max_age_days = round(max(ages_days), 1) if ages_days else 0.0

    # Исключаем двойной учёт файлов, являющихся одновременно и дубликатами, и «тёмными данными»
    dup_excess_ids: set[int] = set()
    for g in duplicate_groups:
        for extra_file in g["files"][1:]:
            dup_excess_ids.add(extra_file.id)
    union_excess_ids = dup_excess_ids | dark_ids
    reclaimable_total_bytes = sum(f.size for f in files if f.id in union_excess_ids)

    # 4. Проблемы качества метаданных (пустые файлы 0 Б, без хеша, без владельца или даты)
    quality_issues = [
        f
        for f in files
        if f.size == 0 or not f.owner or f.owner == "unknown" or f.modified_at is None
    ]

    return {
        "total_files": total_files,
        "total_bytes": total_bytes,
        "duplicate_groups": duplicate_groups,
        "dup_excess_count": dup_excess_count,
        "dup_excess_bytes": dup_excess_bytes,
        "dup_share": round(dup_excess_bytes / total_bytes, 4) if total_bytes > 0 else 0.0,
        "version_groups": version_groups,
        "dark_files": dark_files[:100],
        "dark_count": len(dark_files),
        "dark_bytes": dark_bytes,
        "dark_share": round(dark_bytes / total_bytes, 4) if total_bytes > 0 else 0.0,
        "avg_age_days": avg_age_days,
        "max_age_days": max_age_days,
        "quality_issues_count": len(quality_issues),
        "quality_issues_share": round(len(quality_issues) / total_files, 4) if total_files > 0 else 0.0,
        "reclaimable_total_bytes": reclaimable_total_bytes,
    }
