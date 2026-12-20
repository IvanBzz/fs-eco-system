"""JSON REST API для интерактивного SPA-интерфейса FS Lab."""

import os
import string
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_COST_PER_GB_YEAR_RUB,
    DEFAULT_DARK_DAYS,
    DEFAULT_ENERGY_KWH_PER_GB_YEAR,
    is_path_allowed,
)
from app.database import SessionLocal, get_db
from app.models import (
    AuditLog,
    Backup,
    BenchmarkRun,
    Dataset,
    FSObject,
    Metric,
    Recommendation,
    RetentionRule,
    Source,
    User,
)
from app.queue_backend import queue_backend
from app.security import get_current_user, require_admin
from app.services.audit import log_action
from app.services.backup import create_backup, restore_backup, verify_backup
from app.services.benchmark import (
    ABASHIN_REFERENCE,
    compute_slowdown_table,
    generate_dataset,
    start_benchmark,
)
from app.services.inventory import scan_source
from app.services.metrics import calculate_source_metrics
from app.services.redundancy import analyze_redundancy
from app.services.retention import apply_retention_rule, find_retention_candidates

router = APIRouter(prefix="/api", tags=["api"])

# Хранилище статуса фоновых серий бенчмарков для live-прогресса в UI
_bench_jobs: dict[str, dict] = {}


class SourceCreateIn(BaseModel):
    label: str
    path: str
    device_type: str = "SSD"
    auto_scan: bool = True


class ObjectCreateIn(BaseModel):
    source_id: int
    name: str
    path: str
    type: str = "file"
    size: int = 0
    owner: str = "admin"


class ObjectUpdateIn(BaseModel):
    name: str
    owner: str = ""
    size: int = 0


class SuiteRunIn(BaseModel):
    size_mb: float = 16.0
    counts: list[int] = [200, 1000, 3000]
    operations: list[str] = ["scan", "copy", "hash"]
    device: str = "SSD (NTFS)"
    repeats: int = 3
    target_dir: str = ""


class CalcMetricsIn(BaseModel):
    dark_days: int = DEFAULT_DARK_DAYS
    cost_per_gb_year: float = DEFAULT_COST_PER_GB_YEAR_RUB
    energy_kwh_per_gb_year: float = DEFAULT_ENERGY_KWH_PER_GB_YEAR


class RetentionCreateIn(BaseModel):
    name: str
    extension_pattern: str = "*"
    max_inactive_days: int = 180
    action: str = "archive"


class RetentionApplyIn(BaseModel):
    source_id: Optional[int] = None
    confirmed: bool = True


class BackupCreateIn(BaseModel):
    source_id: int
    kind: str = "full"


class BackupRestoreIn(BaseModel):
    target_dir: str = ""


class RoleChangeIn(BaseModel):
    role: str


@router.get("/overview")
def api_overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sources = db.query(Source).order_by(Source.id.desc()).all()
    src_list = []
    for s in sources:
        cnt, total_sz = (
            db.query(func.count(FSObject.id), func.coalesce(func.sum(FSObject.size), 0))
            .filter(FSObject.source_id == s.id)
            .first()
        )
        m = (
            db.query(Metric)
            .filter(Metric.source_id == s.id)
            .order_by(Metric.calculated_at.desc())
            .first()
        )
        src_list.append(
            {
                "id": s.id,
                "label": s.label,
                "path": s.path,
                "device_type": s.device_type,
                "scanned_at": s.scanned_at.isoformat() if s.scanned_at else None,
                "objects_count": cnt or 0,
                "total_size": total_sz or 0,
                "index_value": m.index_value if m else None,
                "toxicity_value": m.toxicity_value if m else None,
            }
        )

    objects_count = db.query(FSObject).count()
    total_size = db.query(func.coalesce(func.sum(FSObject.size), 0)).scalar() or 0
    runs_count = db.query(BenchmarkRun).filter(BenchmarkRun.status == "completed").count()
    backups_count = db.query(Backup).count()
    latest_metric = db.query(Metric).order_by(Metric.calculated_at.desc()).first()

    return {
        "user": {"id": user.id, "username": user.username, "role": user.role},
        "queue_mode": queue_backend.mode,
        "kpis": {
            "objects_count": objects_count,
            "total_size_bytes": total_size,
            "sources_count": len(src_list),
            "runs_count": runs_count,
            "backups_count": backups_count,
            "index_value": latest_metric.index_value if latest_metric else None,
            "toxicity_value": latest_metric.toxicity_value if latest_metric else None,
            "cost_rub_year": latest_metric.cost_rub_year if latest_metric else 0.0,
            "energy_kwh_year": latest_metric.energy_kwh_year if latest_metric else 0.0,
        },
        "sources": src_list,
        "benchmarks": compute_slowdown_table(db),
        "abashin_reference": ABASHIN_REFERENCE,
    }


@router.get("/browse")
def api_browse(path: str = "", user: User = Depends(get_current_user)):
    """Серверный браузер локальных дисков и каталогов для удобного подключения источников."""
    if not path.strip():
        drives = []
        if os.name == "nt":
            for d in string.ascii_uppercase:
                p = f"{d}:\\"
                if os.path.exists(p):
                    drives.append({"name": p, "path": p})
        else:
            drives.append({"name": "/", "path": "/"})
        return {"current": "", "parent": "", "dirs": drives}

    target = Path(path.strip())
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Каталог не найден")
    if not is_path_allowed(target):
        raise HTTPException(status_code=403, detail="Доступ к каталогу ограничен")

    dirs = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if entry.is_dir(follow_symlinks=False):
                    dirs.append({"name": entry.name, "path": entry.path})
    except OSError:
        pass
    dirs.sort(key=lambda x: x["name"].lower())
    parent = str(target.parent) if target.parent != target else ""
    return {"current": str(target.resolve()), "parent": parent, "dirs": dirs[:120]}


@router.get("/sources/{source_id}/treemap")
def api_source_treemap(
    source_id: int,
    prefix: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Агрегирует инвентаризированные файлы выбранного источника для интерактивного Treemap (с drill-down)."""
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")

    root_norm = str(Path(src.path)).rstrip("\\/")
    cur_prefix = prefix.strip().strip("\\/")
    files = (
        db.query(FSObject)
        .filter(FSObject.source_id == source_id, FSObject.type == "file")
        .all()
    )

    buckets: dict[str, dict] = {}
    total_size = 0
    total_files = 0

    for f in files:
        fpath = f.path
        if fpath.lower().startswith(root_norm.lower()):
            rel = fpath[len(root_norm):].lstrip("\\/").replace("\\", "/")
        else:
            rel = f.name

        if cur_prefix:
            pref_slash = cur_prefix + "/"
            if not rel.startswith(pref_slash):
                continue
            sub_rel = rel[len(pref_slash):]
        else:
            sub_rel = rel

        parts = sub_rel.split("/", 1)
        head = parts[0]
        is_dir = len(parts) > 1
        key = f"{cur_prefix}/{head}" if cur_prefix else head

        if key not in buckets:
            buckets[key] = {
                "name": head,
                "prefix": key,
                "is_dir": is_dir,
                "size": 0,
                "files_count": 0,
                "ext": ("." + head.rsplit(".", 1)[1].lower()) if (not is_dir and "." in head) else "",
            }
        buckets[key]["size"] += f.size
        buckets[key]["files_count"] += 1
        if is_dir:
            buckets[key]["is_dir"] = True
        total_size += f.size
        total_files += 1

    items = sorted(buckets.values(), key=lambda x: x["size"], reverse=True)
    # Если слишком много мелких узлов, сворачиваем хвост в «Прочие»
    if len(items) > 45:
        head_items = items[:44]
        tail = items[44:]
        head_items.append(
            {
                "name": f"Прочие ({len(tail)} поз.)",
                "prefix": "",
                "is_dir": False,
                "size": sum(x["size"] for x in tail),
                "files_count": sum(x["files_count"] for x in tail),
                "ext": "other",
            }
        )
        items = head_items

    return {
        "source": {"id": src.id, "label": src.label, "path": src.path, "device_type": src.device_type},
        "prefix": cur_prefix,
        "total_size": total_size,
        "total_files": total_files,
        "items": items,
    }


@router.post("/sources")
def api_create_source(
    payload: SourceCreateIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    p = Path(payload.path.strip())
    if not p.exists() or not p.is_dir():
        raise HTTPException(status_code=400, detail=f"Каталог не найден: {payload.path}")
    if not is_path_allowed(p):
        raise HTTPException(status_code=403, detail="Каталог запрещён политикой безопасности")

    src = Source(
        label=payload.label.strip() or p.name,
        path=str(p.resolve()),
        device_type=payload.device_type.strip() or "SSD",
        owner_id=user.id,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    log_action(db, user.id, "create_source", "source", src.id, f"Подключён каталог {src.path}")

    scan_res = None
    if payload.auto_scan:
        scan_res = scan_source(db, src, user_id=user.id, compute_hashes=True)
        calculate_source_metrics(db, src, user_id=user.id)

    return {"id": src.id, "label": src.label, "scan": scan_res}


@router.post("/sources/{source_id}/scan")
def api_scan_source(
    source_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")
    res = scan_source(db, src, user_id=user.id, compute_hashes=True)
    metric, _ = calculate_source_metrics(db, src, user_id=user.id)
    return {"scan": res, "index_value": metric.index_value}


@router.delete("/sources/{source_id}")
def api_delete_source(
    source_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")
    label = src.label
    db.delete(src)
    db.commit()
    log_action(db, user.id, "delete_source", "source", source_id, f"Удалён источник {label}")
    return {"deleted": True}


@router.get("/objects")
def api_objects(
    source_id: str = "",
    q: str = "",
    obj_type: str = "",
    sort_by: str = "size",
    order: str = "desc",
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=5, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(FSObject)
    if source_id.strip().isdigit():
        query = query.filter(FSObject.source_id == int(source_id))
    if q.strip():
        pat = f"%{q.strip()}%"
        query = query.filter(
            (FSObject.name.ilike(pat))
            | (FSObject.path.ilike(pat))
            | (FSObject.owner.ilike(pat))
            | (FSObject.sha256.ilike(pat))
        )
    if obj_type in ("file", "dir"):
        query = query.filter(FSObject.type == obj_type)

    col_map = {
        "name": FSObject.name,
        "size": FSObject.size,
        "modified_at": FSObject.modified_at,
        "accessed_at": FSObject.accessed_at,
        "type": FSObject.type,
    }
    col = col_map.get(sort_by, FSObject.size)
    query = query.order_by(col.desc() if order == "desc" else col.asc())
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()

    return {
        "total": total,
        "page": page,
        "total_pages": max(1, (total + per_page - 1) // per_page),
        "items": [
            {
                "id": o.id,
                "source_id": o.source_id,
                "name": o.name,
                "path": o.path,
                "type": o.type,
                "size": o.size,
                "owner": o.owner,
                "modified_at": o.modified_at.strftime("%Y-%m-%d %H:%M") if o.modified_at else "—",
                "accessed_at": o.accessed_at.strftime("%Y-%m-%d %H:%M") if o.accessed_at else "—",
                "sha256": o.sha256[:12] if o.sha256 else "—",
                "archived": o.archived,
            }
            for o in items
        ],
    }


@router.put("/objects/{object_id}")
def api_update_object(
    object_id: int,
    payload: ObjectUpdateIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    obj = db.query(FSObject).filter(FSObject.id == object_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Объект не найден")
    old_name = obj.name
    obj.name = payload.name.strip() or obj.name
    obj.owner = payload.owner.strip() or obj.owner
    obj.size = max(0, payload.size)
    obj.modified_at = datetime.now()
    db.commit()
    log_action(db, user.id, "update_object", "fs_object", obj.id, f"{old_name} -> {obj.name}, size={obj.size}")
    return {"ok": True}


@router.delete("/objects/{object_id}")
def api_delete_object(
    object_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    obj = db.query(FSObject).filter(FSObject.id == object_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Объект не найден")
    name = obj.name
    db.delete(obj)
    db.commit()
    log_action(db, user.id, "delete_object", "fs_object", object_id, f"Удалена запись {name}")
    return {"ok": True}


def _run_suite_worker(job_id: str, payload: SuiteRunIn, user_id: int):
    job = _bench_jobs[job_id]
    db = SessionLocal()
    try:
        base_dir = Path(payload.target_dir.strip()) if payload.target_dir.strip() else None
        if base_dir:
            base_dir.mkdir(parents=True, exist_ok=True)
        total_steps = len(payload.counts) * (1 + len(payload.operations))
        done = 0

        for cnt in payload.counts:
            ds_name = f"lab_{int(payload.size_mb)}MB_{cnt}f"
            job["log"].append(f"[GEN] Создание набора {ds_name} ({cnt} файлов, {payload.size_mb} МБ)...")
            ds = generate_dataset(
                db,
                name=ds_name,
                total_size_mb=payload.size_mb,
                file_count=cnt,
                depth=2,
                base_dir=base_dir,
                user_id=user_id,
            )
            done += 1
            job["progress"] = int(done / total_steps * 100)

            for op in payload.operations:
                job["log"].append(f"[RUN] {op.upper()} на {ds_name} ({payload.repeats} повтора)...")
                run = start_benchmark(
                    db,
                    dataset_id=ds.id,
                    operation=op,
                    device=payload.device,
                    repeats=payload.repeats,
                    user_id=user_id,
                    sync=True,
                )
                job["log"].append(
                    f"      -> медиана: {run.median_duration_s} с | {run.median_throughput_mb_s} МБ/с | {run.median_objects_per_s} ф./с"
                )
                done += 1
                job["progress"] = int(done / total_steps * 100)

        job["status"] = "completed"
        job["progress"] = 100
        job["log"].append("[DONE] Серия замеров завершена.")
    except Exception as exc:
        job["status"] = "failed"
        job["log"].append(f"[ERR] {exc}")
    finally:
        db.close()


@router.post("/benchmarks/suite")
def api_run_benchmark_suite(
    payload: SuiteRunIn,
    user: User = Depends(require_admin),
):
    if not payload.counts or not payload.operations:
        raise HTTPException(status_code=400, detail="Укажите наборы и операции")
    if payload.target_dir.strip() and not is_path_allowed(Path(payload.target_dir.strip())):
        raise HTTPException(status_code=403, detail="Указанный каталог запрещён политикой безопасности")

    job_id = uuid.uuid4().hex[:10]
    _bench_jobs[job_id] = {"id": job_id, "status": "running", "progress": 2, "log": ["[INIT] Старт серии замеров..."]}
    t = threading.Thread(target=_run_suite_worker, args=(job_id, payload, user.id), daemon=True)
    t.start()
    return {"job_id": job_id}


@router.get("/benchmarks/jobs/{job_id}")
def api_benchmark_job_status(job_id: str, user: User = Depends(get_current_user)):
    job = _bench_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return job


@router.get("/analytics/{source_id}")
def api_analytics(
    source_id: int,
    dark_days: int = DEFAULT_DARK_DAYS,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")

    latest = (
        db.query(Metric)
        .filter(Metric.source_id == source_id)
        .order_by(Metric.calculated_at.desc())
        .first()
    )
    recs = (
        db.query(Recommendation).filter(Recommendation.metrics_id == latest.id).all()
        if latest
        else []
    )
    red = analyze_redundancy(db, source_id, dark_days=dark_days)

    return {
        "source": {"id": src.id, "label": src.label, "path": src.path},
        "metric": (
            {
                "id": latest.id,
                "calculated_at": latest.calculated_at.strftime("%Y-%m-%d %H:%M"),
                "total_objects": latest.total_objects,
                "total_size_bytes": latest.total_size_bytes,
                "objects_per_gb": latest.objects_per_gb,
                "slowdown_k": latest.slowdown_k,
                "dup_share": latest.dup_share,
                "dark_share": latest.dark_share,
                "quality_issues_share": latest.quality_issues_share,
                "index_value": latest.index_value,
                "toxicity_value": latest.toxicity_value,
                "cost_rub_year": latest.cost_rub_year,
                "energy_kwh_year": latest.energy_kwh_year,
                "excess_cost_rub_year": latest.excess_cost_rub_year,
                "excess_energy_kwh_year": latest.excess_energy_kwh_year,
            }
            if latest
            else None
        ),
        "recommendations": [
            {
                "category": r.category,
                "text": r.text,
                "expected_gain_mb": r.expected_gain_mb,
                "expected_speedup": r.expected_speedup,
            }
            for r in recs
        ],
        "redundancy": {
            "total_files": red["total_files"],
            "total_bytes": red["total_bytes"],
            "dup_excess_count": red["dup_excess_count"],
            "dup_excess_bytes": red["dup_excess_bytes"],
            "dark_count": red["dark_count"],
            "dark_bytes": red["dark_bytes"],
            "avg_age_days": red["avg_age_days"],
            "max_age_days": red["max_age_days"],
            "reclaimable_total_bytes": red["reclaimable_total_bytes"],
            "duplicate_groups": [
                {
                    "sha256": g["sha256"],
                    "count": g["count"],
                    "reclaimable_bytes": g["reclaimable_bytes"],
                    "names": [f.name for f in g["files"][:5]],
                }
                for g in red["duplicate_groups"][:25]
            ],
            "version_groups": [
                {
                    "base_name": g["base_name"],
                    "count": g["count"],
                    "reclaimable_bytes": g["reclaimable_bytes"],
                    "names": [f.name for f in g["files"][:5]],
                }
                for g in red["version_groups"][:25]
            ],
            "dark_files": [
                {
                    "name": f.name,
                    "size": f.size,
                    "accessed_at": f.accessed_at.strftime("%Y-%m-%d") if f.accessed_at else "—",
                }
                for f in red["dark_files"][:25]
            ],
        },
    }


@router.post("/analytics/{source_id}/calculate")
def api_calculate_metrics(
    source_id: int,
    payload: CalcMetricsIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")
    metric, _ = calculate_source_metrics(
        db,
        src,
        user_id=user.id,
        dark_days=payload.dark_days,
        cost_per_gb_year=payload.cost_per_gb_year,
        energy_kwh_per_gb_year=payload.energy_kwh_per_gb_year,
    )
    return {"ok": True, "index_value": metric.index_value}


@router.get("/retention")
def api_retention_list(
    source_id: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rules = db.query(RetentionRule).order_by(RetentionRule.id.desc()).all()
    out = []
    for r in rules:
        cands = find_retention_candidates(db, r, source_id=source_id)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "extension_pattern": r.extension_pattern,
                "max_inactive_days": r.max_inactive_days,
                "action": r.action,
                "enabled": r.enabled,
                "candidates_count": len(cands),
                "candidates_mb": round(sum(c.size for c in cands) / (1024 * 1024), 2),
            }
        )
    return {"rules": out}


@router.post("/retention")
def api_retention_create(
    payload: RetentionCreateIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.action not in ("archive", "delete"):
        raise HTTPException(status_code=400, detail="Допустимые действия: archive, delete")
    rule = RetentionRule(
        name=payload.name.strip() or "Правило хранения",
        extension_pattern=payload.extension_pattern.strip() or "*",
        max_inactive_days=max(1, payload.max_inactive_days),
        action=payload.action,
        enabled=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    log_action(db, user.id, "create_retention_rule", "retention_rule", rule.id, f"Создано правило '{rule.name}'")
    return {"id": rule.id}


@router.post("/retention/{rule_id}/apply")
def api_retention_apply(
    rule_id: int,
    payload: RetentionApplyIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rule = db.query(RetentionRule).filter(RetentionRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Правило не найдено")
    return apply_retention_rule(
        db, rule, source_id=payload.source_id, confirmed=payload.confirmed, user_id=user.id
    )


@router.get("/backups")
def api_backups_list(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sources = {s.id: s.label for s in db.query(Source).all()}
    backups = db.query(Backup).order_by(Backup.created_at.desc()).all()
    return {
        "backups": [
            {
                "id": b.id,
                "source_id": b.source_id,
                "source_label": sources.get(b.source_id, str(b.source_id)),
                "kind": b.kind,
                "parent_backup_id": b.parent_backup_id,
                "files_count": b.files_count,
                "size_bytes": b.size_bytes,
                "checksum": b.checksum[:16],
                "verified": b.verified,
                "created_at": b.created_at.strftime("%Y-%m-%d %H:%M"),
            }
            for b in backups
        ]
    }


@router.post("/backups")
def api_backup_create(
    payload: BackupCreateIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == payload.source_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Источник не найден")
    b = create_backup(db, src, kind=payload.kind, user_id=user.id)
    return {"id": b.id, "kind": b.kind, "files_count": b.files_count}


@router.post("/backups/{backup_id}/verify")
def api_backup_verify(
    backup_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = db.query(Backup).filter(Backup.id == backup_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Копия не найдена")
    ok = verify_backup(db, b, user_id=user.id, persist=(user.role == "admin"))
    return {"id": b.id, "verified": ok}


@router.post("/backups/{backup_id}/restore")
def api_backup_restore(
    backup_id: int,
    payload: BackupRestoreIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    b = db.query(Backup).filter(Backup.id == backup_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Копия не найдена")
    try:
        return restore_backup(db, b, target_dir=payload.target_dir, user_id=user.id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/audit")
def api_audit(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    users_map = {u.id: u.username for u in db.query(User).all()}
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(100).all()
    return {
        "logs": [
            {
                "id": l.id,
                "timestamp": l.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "username": users_map.get(l.user_id, "system"),
                "action": l.action,
                "object_type": l.object_type,
                "object_id": l.object_id,
                "details": l.details or "",
            }
            for l in logs
        ]
    }


@router.get("/users")
def api_users(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id.asc()).all()
    return {
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "role": u.role,
                "created_at": u.created_at.strftime("%Y-%m-%d %H:%M"),
            }
            for u in users
        ]
    }


@router.post("/users/{target_id}/role")
def api_change_role(
    target_id: int,
    payload: RoleChangeIn,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.role not in ("admin", "auditor"):
        raise HTTPException(status_code=400, detail="Некорректная роль")
    target = db.query(User).filter(User.id == target_id).first()
    if not target or target.id == user.id:
        raise HTTPException(status_code=400, detail="Невозможно изменить роль этого пользователя")
    old = target.role
    target.role = payload.role
    db.commit()
    log_action(db, user.id, "change_role", "user", target.id, f"{target.username}: {old} -> {payload.role}")
    return {"ok": True}
