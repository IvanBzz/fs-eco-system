"""Роутер генерации тестовых наборов и проведения бенчмарков операций ФС."""

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import BenchmarkRun, Dataset, User
from app.queue_backend import queue_backend
from app.security import get_current_user, require_admin
from app.services.benchmark import (
    ABASHIN_REFERENCE,
    compute_slowdown_table,
    generate_dataset,
    start_benchmark,
)

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


@router.get("", response_class=HTMLResponse)
def benchmarks_page(
    request: Request,
    msg: str = "",
    err: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    datasets = db.query(Dataset).order_by(Dataset.object_count.asc()).all()
    runs = db.query(BenchmarkRun).order_by(BenchmarkRun.id.desc()).limit(50).all()
    ds_map = {d.id: d for d in datasets}
    summary = compute_slowdown_table(db)
    return request.app.state.templates.TemplateResponse(
        request,
        "benchmarks.html",
        {
            "user": user,
            "datasets": datasets,
            "runs": runs,
            "ds_map": ds_map,
            "summary": summary,
            "abashin_ref": ABASHIN_REFERENCE,
            "queue_mode": queue_backend.mode,
            "msg": msg,
            "err": err,
        },
    )


@router.post("/datasets/generate")
def dataset_generate_route(
    name: str = Form(...),
    total_size_mb: float = Form(20.0),
    file_count: int = Form(1000),
    depth: int = Form(2),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        ds = generate_dataset(
            db,
            name=name,
            total_size_mb=total_size_mb,
            file_count=file_count,
            depth=depth,
            user_id=user.id,
        )
        return RedirectResponse(
            url=f"/benchmarks?msg=Набор+{ds.name}+создан+({ds.object_count}+файлов)",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/benchmarks?err={exc}", status_code=303)


@router.post("/run")
def benchmark_run_route(
    dataset_id: int = Form(...),
    operation: str = Form("scan"),
    device: str = Form("SSD"),
    repeats: int = Form(3),
    sync_mode: Optional[str] = Form(None),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        run = start_benchmark(
            db,
            dataset_id=dataset_id,
            operation=operation,
            device=device,
            repeats=repeats,
            user_id=user.id,
            sync=(sync_mode == "on"),
        )
        return RedirectResponse(
            url=f"/benchmarks?msg=Прогон+#{run.id}+({run.status})",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(url=f"/benchmarks?err={exc}", status_code=303)


@router.get("/api/summary", response_class=JSONResponse)
def benchmark_summary_api(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"summary": compute_slowdown_table(db), "abashin_reference": ABASHIN_REFERENCE}
