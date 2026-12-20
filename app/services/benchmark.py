"""Генератор тестовых наборов данных и бенчмарк операций ФС (scan, copy, hash)."""

import hashlib
import os
import shutil
import statistics
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import DATASETS_DIR
from app.database import SessionLocal
from app.models import BenchmarkRun, Dataset, Measurement
from app.queue_backend import queue_backend
from app.services.audit import log_action

# Справочные данные из табл. 2.3.1 и 2.3.2 монографии В.Г. Абашина «Экология данных» (2025)
ABASHIN_REFERENCE = [
    {
        "label": "Источник 1 (Абашин, табл. 2.3.1–2.3.2)",
        "size_gb": 99,
        "objects": 261_428,
        "objects_per_gb": 2641,
        "ssd_gb_s": 0.45,
        "noname_flash_gb_s": 0.40,
        "high_speed_flash_gb_s": 2.06,
    },
    {
        "label": "Источник 2 (Абашин, табл. 2.3.1–2.3.2)",
        "size_gb": 92,
        "objects": 137_862,
        "objects_per_gb": 1498,
        "ssd_gb_s": 1.36,
        "noname_flash_gb_s": 0.34,
        "high_speed_flash_gb_s": 3.66,
    },
]


def generate_dataset(
    db: Session,
    name: str,
    total_size_mb: float,
    file_count: int,
    depth: int = 2,
    base_dir: Optional[Path] = None,
    user_id: Optional[int] = None,
) -> Dataset:
    """Создаёт тестовый набор файлов заданного суммарного объёма и количества объектов."""
    if file_count < 1:
        raise ValueError("Количество файлов должно быть >= 1")
    if total_size_mb <= 0:
        raise ValueError("Объём набора должен быть > 0 МБ")
    depth = max(1, min(depth, 5))

    safe_slug = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in name.strip()) or "dataset"
    target_root = (base_dir or DATASETS_DIR) / f"{safe_slug}_{int(time.time())}"
    target_root.mkdir(parents=True, exist_ok=True)

    total_bytes = int(total_size_mb * 1024 * 1024)
    per_file_bytes = max(1, total_bytes // file_count)
    remainder = max(0, total_bytes - per_file_bytes * file_count)

    # Распределяем файлы по подкаталогам, чтобы не перегружать один каталог
    buckets_per_level = max(2, min(16, int(file_count ** (1.0 / (depth + 1))) + 1))
    leaf_dirs: list[Path] = [target_root]
    for _lvl in range(depth):
        next_dirs = []
        for parent in leaf_dirs:
            for b in range(buckets_per_level):
                sub = parent / f"d{b:02d}"
                sub.mkdir(exist_ok=True)
                next_dirs.append(sub)
        leaf_dirs = next_dirs

    # Подготавливаем буфер псевдослучайных данных для быстрой записи
    seed_block = os.urandom(min(per_file_bytes, 65536))
    actual_bytes = 0
    num_leaves = len(leaf_dirs)

    for i in range(file_count):
        folder = leaf_dirs[i % num_leaves]
        fpath = folder / f"obj_{i:06d}.bin"
        fsize = per_file_bytes + (remainder if i == file_count - 1 else 0)
        with open(fpath, "wb") as f:
            remaining = fsize
            # Добавляем уникальный заголовок, чтобы файлы не были полными дубликатами
            header = f"FSECO-{i:08d}-".encode("ascii")
            if remaining <= len(header):
                f.write(header[:remaining])
            else:
                f.write(header)
                remaining -= len(header)
                while remaining > 0:
                    chunk_len = min(remaining, len(seed_block))
                    f.write(seed_block[:chunk_len])
                    remaining -= chunk_len
        actual_bytes += fsize

    ds = Dataset(
        name=name.strip() or safe_slug,
        path=str(target_root.resolve()),
        total_size=actual_bytes,
        object_count=file_count,
        depth=depth,
        generated=True,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)

    log_action(
        db,
        user_id,
        "generate_dataset",
        "dataset",
        ds.id,
        f"Сгенерирован набор '{ds.name}': {file_count} файлов, {actual_bytes / (1024*1024):.2f} МБ",
    )
    return ds


def _op_scan(root: Path) -> tuple[int, int]:
    """Обход дерева каталогов с чтением stat-метаданных через os.scandir."""
    count = 0
    total_bytes = 0
    stack = [root]
    while stack:
        cur = stack.pop()
        with os.scandir(cur) as it:
            for entry in it:
                count += 1
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                else:
                    total_bytes += entry.stat(follow_symlinks=False).st_size
    return count, total_bytes


def _op_hash(root: Path) -> tuple[int, int]:
    """Последовательный обход и вычисление SHA-256 для каждого файла."""
    count = 0
    total_bytes = 0
    stack = [root]
    while stack:
        cur = stack.pop()
        with os.scandir(cur) as it:
            for entry in it:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                else:
                    count += 1
                    h = hashlib.sha256()
                    with open(entry.path, "rb") as f:
                        while True:
                            chunk = f.read(1024 * 1024)
                            if not chunk:
                                break
                            h.update(chunk)
                            total_bytes += len(chunk)
                    _ = h.hexdigest()
    return count, total_bytes


def _op_copy_timed(root: Path, temp_parent: Optional[Path] = None) -> tuple[float, int, int]:
    """Измеряет чистое время копирования дерева каталогов без учёта mkdtemp и последующей очистки."""
    parent = temp_parent or root.parent
    tmp_dir = Path(tempfile.mkdtemp(prefix="fseco_copy_", dir=str(parent)))
    dst = tmp_dir / "copy_target"
    try:
        t0 = time.perf_counter()
        shutil.copytree(root, dst, copy_function=shutil.copy2)
        dt = max(time.perf_counter() - t0, 1e-6)
        count, total_bytes = _op_scan(dst)
        return dt, count, total_bytes
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def execute_benchmark_run(run_id: int) -> None:
    """Выполняет серию повторов бенчмарка и сохраняет результаты в БД (вызывается синхронно или через RQ)."""
    db = SessionLocal()
    try:
        run = db.query(BenchmarkRun).filter(BenchmarkRun.id == run_id).first()
        if not run:
            return
        ds = db.query(Dataset).filter(Dataset.id == run.dataset_id).first()
        if not ds or not Path(ds.path).exists():
            run.status = "failed"
            run.error_message = "Каталог тестового набора не найден на диске."
            run.finished_at = datetime.utcnow()
            db.commit()
            return

        run.status = "running"
        run.started_at = datetime.utcnow()
        db.commit()

        root = Path(ds.path)
        durations: list[float] = []
        throughputs: list[float] = []
        obj_rates: list[float] = []

        for rep in range(1, run.repeats + 1):
            if run.operation == "copy":
                dt, cnt, sz = _op_copy_timed(root)
            else:
                t0 = time.perf_counter()
                if run.operation == "scan":
                    cnt, sz = _op_scan(root)
                elif run.operation == "hash":
                    cnt, sz = _op_hash(root)
                else:
                    raise ValueError(f"Неизвестная операция: {run.operation}")
                dt = max(time.perf_counter() - t0, 1e-6)

            size_mb = (sz or ds.total_size) / (1024 * 1024)
            obj_cnt = ds.object_count or cnt
            tp_mb_s = size_mb / dt
            ops = obj_cnt / dt

            m = Measurement(
                run_id=run.id,
                repeat_no=rep,
                duration_s=round(dt, 4),
                throughput_mb_s=round(tp_mb_s, 3),
                objects_per_s=round(ops, 2),
            )
            db.add(m)
            durations.append(dt)
            throughputs.append(tp_mb_s)
            obj_rates.append(ops)

        run.median_duration_s = round(statistics.median(durations), 4)
        run.median_throughput_mb_s = round(statistics.median(throughputs), 3)
        run.median_objects_per_s = round(statistics.median(obj_rates), 2)
        run.status = "completed"
        run.finished_at = datetime.utcnow()
        db.commit()

        # Инвалидируем кеш сводки бенчмарков в Redis/локальном кеше
        queue_backend.cache_delete("benchmark_summary")
        log_action(
            db,
            run.user_id,
            "benchmark_completed",
            "benchmark_run",
            run.id,
            f"Бенчмарк {run.operation} ({ds.name}): медиана {run.median_duration_s} с, {run.median_throughput_mb_s} МБ/с",
        )
    except Exception as exc:
        db.rollback()
        run = db.query(BenchmarkRun).filter(BenchmarkRun.id == run_id).first()
        if run:
            run.status = "failed"
            run.error_message = str(exc)
            run.finished_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()


def start_benchmark(
    db: Session,
    dataset_id: int,
    operation: str,
    device: str = "SSD",
    repeats: int = 3,
    user_id: Optional[int] = None,
    sync: bool = False,
) -> BenchmarkRun:
    if operation not in ("scan", "copy", "hash"):
        raise ValueError("Допустимые операции: scan, copy, hash")
    repeats = max(1, min(repeats, 10))
    run = BenchmarkRun(
        dataset_id=dataset_id,
        device=device.strip() or "SSD",
        operation=operation,
        repeats=repeats,
        status="queued",
        user_id=user_id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    queue_backend.enqueue(execute_benchmark_run, run.id, sync=sync)
    if sync:
        db.refresh(run)
    return run


def compute_slowdown_table(db: Session) -> list[dict]:
    """Строит сводную таблицу замедления k относительно набора с наименьшим числом объектов."""
    cached = queue_backend.cache_get("benchmark_summary")
    if cached is not None:
        return cached

    runs = (
        db.query(BenchmarkRun)
        .filter(BenchmarkRun.status == "completed")
        .order_by(BenchmarkRun.id.desc())
        .all()
    )
    # Берём последний завершённый прогон для каждой пары (dataset_id, operation, device)
    latest: dict[tuple[int, str, str], BenchmarkRun] = {}
    for r in runs:
        key = (r.dataset_id, r.operation, r.device)
        if key not in latest:
            latest[key] = r

    datasets_map = {d.id: d for d in db.query(Dataset).all()}
    # Группируем по (operation, device, округлённый объём МБ), чтобы не смешивать серии разного объёма
    grouped: dict[tuple[str, str, int], list[tuple[Dataset, BenchmarkRun]]] = {}
    for (ds_id, op, dev), run in latest.items():
        ds = datasets_map.get(ds_id)
        if not ds:
            continue
        size_bucket = round(ds.total_size / (1024 * 1024))
        grouped.setdefault((op, dev, size_bucket), []).append((ds, run))

    rows: list[dict] = []
    for (op, dev, _bucket), items in grouped.items():
        items.sort(key=lambda pair: pair[0].object_count)
        base_ds, base_run = items[0]
        base_tp = base_run.median_throughput_mb_s or 1e-6
        for ds, run in items:
            tp = run.median_throughput_mb_s or 1e-6
            k_slowdown = round(base_tp / tp, 3) if tp > 0 else 1.0
            size_gb = max(ds.total_size / (1024 ** 3), 1e-6)
            rows.append(
                {
                    "run_id": run.id,
                    "dataset_id": ds.id,
                    "dataset_name": ds.name,
                    "object_count": ds.object_count,
                    "total_size_mb": round(ds.total_size / (1024 * 1024), 2),
                    "objects_per_gb": round(ds.object_count / size_gb, 1),
                    "device": dev,
                    "operation": op,
                    "median_duration_s": run.median_duration_s,
                    "median_throughput_mb_s": run.median_throughput_mb_s,
                    "median_objects_per_s": run.median_objects_per_s,
                    "slowdown_k": k_slowdown,
                }
            )

    rows.sort(key=lambda x: (x["device"], x["operation"], x["object_count"]))
    queue_backend.cache_set("benchmark_summary", rows, ttl_seconds=120)
    return rows
