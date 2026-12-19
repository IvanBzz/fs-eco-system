"""Роутер аналитики экологичности, избыточности, стоимости и рекомендаций."""

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_COST_PER_GB_YEAR_RUB,
    DEFAULT_DARK_DAYS,
    DEFAULT_ENERGY_KWH_PER_GB_YEAR,
)
from app.database import get_db
from app.models import Metric, Recommendation, Source, User
from app.security import get_current_user, require_admin
from app.services.metrics import calculate_source_metrics
from app.services.redundancy import analyze_redundancy

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_class=HTMLResponse)
def analytics_page(
    request: Request,
    source_id: Optional[int] = None,
    dark_days: int = DEFAULT_DARK_DAYS,
    msg: str = "",
    err: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sources = db.query(Source).order_by(Source.id.desc()).all()
    selected_source = None
    if source_id:
        selected_source = db.query(Source).filter(Source.id == source_id).first()
    elif sources:
        selected_source = sources[0]

    latest_metric = None
    metric_history = []
    recommendations = []
    redundancy = None

    if selected_source:
        metric_history = (
            db.query(Metric)
            .filter(Metric.source_id == selected_source.id)
            .order_by(Metric.calculated_at.desc())
            .limit(20)
            .all()
        )
        if metric_history:
            latest_metric = metric_history[0]
            recommendations = (
                db.query(Recommendation)
                .filter(Recommendation.metrics_id == latest_metric.id)
                .all()
            )
        redundancy = analyze_redundancy(db, selected_source.id, dark_days=dark_days)

    return request.app.state.templates.TemplateResponse(
        request,
        "analytics.html",
        {
            "user": user,
            "sources": sources,
            "selected_source": selected_source,
            "latest_metric": latest_metric,
            "metric_history": list(reversed(metric_history)),
            "recommendations": recommendations,
            "redundancy": redundancy,
            "dark_days": dark_days,
            "default_cost": DEFAULT_COST_PER_GB_YEAR_RUB,
            "default_energy": DEFAULT_ENERGY_KWH_PER_GB_YEAR,
            "msg": msg,
            "err": err,
        },
    )


@router.post("/calculate")
def calculate_metrics_route(
    source_id: int = Form(...),
    dark_days: int = Form(DEFAULT_DARK_DAYS),
    cost_per_gb_year: float = Form(DEFAULT_COST_PER_GB_YEAR_RUB),
    energy_kwh_per_gb_year: float = Form(DEFAULT_ENERGY_KWH_PER_GB_YEAR),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src = db.query(Source).filter(Source.id == source_id).first()
    if not src:
        return RedirectResponse(url="/analytics?err=Источник+не+найден", status_code=303)
    calculate_source_metrics(
        db,
        src,
        user_id=user.id,
        dark_days=dark_days,
        cost_per_gb_year=cost_per_gb_year,
        energy_kwh_per_gb_year=energy_kwh_per_gb_year,
    )
    return RedirectResponse(
        url=f"/analytics?source_id={source_id}&dark_days={dark_days}&msg=Метрики+пересчитаны",
        status_code=303,
    )


@router.get("/export.csv")
def export_metrics_csv(
    source_id: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Metric).order_by(Metric.calculated_at.desc())
    if source_id:
        q = q.filter(Metric.source_id == source_id)
    rows = q.all()

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "id",
            "source_id",
            "calculated_at",
            "total_objects",
            "total_size_bytes",
            "objects_per_gb",
            "slowdown_k",
            "dup_share",
            "dark_share",
            "quality_issues_share",
            "toxicity_value",
            "index_value",
            "cost_rub_year",
            "energy_kwh_year",
        ]
    )
    for m in rows:
        writer.writerow(
            [
                m.id,
                m.source_id,
                m.calculated_at.isoformat(),
                m.total_objects,
                m.total_size_bytes,
                m.objects_per_gb,
                m.slowdown_k,
                m.dup_share,
                m.dark_share,
                m.quality_issues_share,
                m.toxicity_value,
                m.index_value,
                m.cost_rub_year,
                m.energy_kwh_year,
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=fs_eco_metrics.csv"},
    )
