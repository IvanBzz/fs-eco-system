"""Точка входа веб-приложения «Система оценки влияния количества объектов ФС на скорость операций с данными»."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import SessionLocal, get_db, init_db
from app.models import Backup, BenchmarkRun, FSObject, Metric, Source, User
from app.queue_backend import queue_backend
from app.routers import admin, analytics, auth, backups, benchmarks, objects, retention, sources
from app.security import ensure_default_users, get_optional_user
from app.services.benchmark import compute_slowdown_table

BASE_APP_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        ensure_default_users(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="FS Ecology System — Экология данных",
    description="Веб-система оценки влияния количества объектов файловой системы на скорость операций с данными",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(BASE_APP_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_APP_DIR / "templates"))
app.state.templates = templates

app.include_router(auth.router)
app.include_router(sources.router)
app.include_router(objects.router)
app.include_router(benchmarks.router)
app.include_router(analytics.router)
app.include_router(backups.router)
app.include_router(retention.router)
app.include_router(admin.router)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 401 and "text/html" in request.headers.get("accept", "text/html"):
        return RedirectResponse(url="/login", status_code=303)
    titles = {
        401: "Требуется авторизация",
        403: "Доступ запрещён",
        404: "Страница не найдена",
    }
    hints = {
        401: "Войдите в систему под своей учётной записью.",
        403: "У вашей роли недостаточно прав для выполнения этой операции. Обратитесь к администратору хранилища.",
        404: "Проверьте корректность адреса или вернитесь на главную панель.",
    }
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "user": None,
            "code": exc.status_code,
            "title": titles.get(exc.status_code, "Ошибка запроса"),
            "detail": exc.detail,
            "hint": hints.get(exc.status_code, "Повторите запрос или вернитесь на главную страницу."),
        },
        status_code=exc.status_code,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "user": None,
            "code": 500,
            "title": "Внутренняя ошибка приложения",
            "detail": "Во время обработки запроса возникла непредвиденная ошибка.",
            "hint": "Приложение перехватило исключение и продолжает работу. Проверьте параметры ввода и повторите операцию.",
        },
        status_code=500,
    )


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    users_count = db.query(User).count()
    sources_count = db.query(Source).count()
    objects_count = db.query(FSObject).count()
    total_size_bytes = db.query(func.coalesce(func.sum(FSObject.size), 0)).scalar() or 0
    runs_count = db.query(BenchmarkRun).filter(BenchmarkRun.status == "completed").count()
    backups_count = db.query(Backup).count()

    latest_metric = db.query(Metric).order_by(Metric.calculated_at.desc()).first()
    metric_history = (
        db.query(Metric).order_by(Metric.calculated_at.asc()).limit(15).all()
    )
    bench_summary = compute_slowdown_table(db)

    # Распределение объёма по типам/расширениям (топ-6)
    ext_totals: dict[str, int] = {}
    for name, sz in db.query(FSObject.name, FSObject.size).filter(FSObject.type == "file").all():
        ext = "." + name.rsplit(".", 1)[1].lower() if "." in name else "(без расш.)"
        ext_totals[ext] = ext_totals.get(ext, 0) + (sz or 0)
    top_exts = sorted(ext_totals.items(), key=lambda x: x[1], reverse=True)[:6]

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "users_count": users_count,
            "sources_count": sources_count,
            "objects_count": objects_count,
            "total_size_mb": round(total_size_bytes / (1024 * 1024), 2),
            "runs_count": runs_count,
            "backups_count": backups_count,
            "latest_metric": latest_metric,
            "metric_history": metric_history,
            "bench_summary": bench_summary,
            "top_exts": top_exts,
            "queue_mode": queue_backend.mode,
        },
    )


@app.get("/about", response_class=HTMLResponse)
def about_page(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    return templates.TemplateResponse(request, "about.html", {"user": user})
