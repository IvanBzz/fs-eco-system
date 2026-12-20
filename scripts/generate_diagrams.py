"""Генерация диаграмм архитектуры и ER-схемы БД для пояснительной записки (matplotlib)."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

OUT_DIR = Path(__file__).resolve().parent.parent / "experiment_results"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def draw_architecture():
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=180)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc="#eff6ff", ec="#1d4ed8"):
        rect = mpatches.FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.08,rounding_size=0.12", facecolor=fc, edgecolor=ec, linewidth=1.6
        )
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h - 0.25, title, ha="center", va="top", fontsize=9.5, fontweight="bold", color="#0f172a")
        ax.text(x + w / 2, y + h / 2 - 0.15, body, ha="center", va="center", fontsize=8.0, color="#334155")

    def arrow(x1, y1, x2, y2):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", color="#475569", lw=1.5))

    ax.text(5, 5.75, "Архитектура веб-системы оценки влияния числа объектов ФС (FS Ecology System)", ha="center", va="center", fontsize=11, fontweight="bold")

    # Клиентский слой
    box(0.4, 4.3, 9.2, 1.0, "Клиентский уровень (Браузер)", "Веб-интерфейс Jinja2 + Chart.js (Дашборд, Источники, Реестр объектов, Бенчмарк, Экологичность, Бэкапы, Retention, Аудит)", "#f0fdf4", "#15803d")

    # Веб-сервер
    box(0.4, 2.6, 4.3, 1.2, "Веб-приложение (FastAPI + Uvicorn)", "Роутеры HTTP/REST, RBAC (admin / auditor),\nсессии (itsdangerous), bcrypt-аутентификация,\nобработчики ошибок (401/403/404/500)", "#eff6ff", "#1d4ed8")

    # Сервисный слой
    box(5.3, 2.6, 4.3, 1.2, "Сервисный слой (Python 3.11)", "inventory.py (os.scandir, SHA-256)\nbenchmark.py (генератор + scan/copy/hash)\nredundancy.py, metrics.py, backup.py, retention.py", "#eff6ff", "#1d4ed8")

    # Хранилища
    box(0.4, 0.4, 2.8, 1.5, "Реляционная БД\n(SQLite / PostgreSQL)", "SQLAlchemy ORM\n11 таблиц: users, sources,\nfs_objects, datasets, metrics,\nbenchmark_runs, backups и др.", "#fefce8", "#a16207")
    box(3.6, 0.4, 2.8, 1.5, "Нереляционное хранилище\n(Redis + RQ)", "Кеш сводки бенчмарков,\nочередь фоновых прогонов\n(fallback: ThreadPoolExecutor)", "#fef2f2", "#b91c1c")
    box(6.8, 0.4, 2.8, 1.5, "Файловая система\n(SSD / USB-Flash)", "Исследуемые каталоги,\nтестовые наборы,\nархивы бэкапов и retention", "#f5f3ff", "#6d28d9")

    arrow(2.5, 4.3, 2.5, 3.85)
    arrow(4.7, 3.2, 5.3, 3.2)
    arrow(1.8, 2.6, 1.8, 1.95)
    arrow(6.2, 2.6, 5.0, 1.95)
    arrow(8.2, 2.6, 8.2, 1.95)
    arrow(5.6, 2.6, 2.9, 1.95)

    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_architecture.png")
    plt.close(fig)


def draw_er_diagram():
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(10.5, 6.4), dpi=180)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 7)
    ax.axis("off")

    def tbl(x, y, w, h, name, fields):
        rect = mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05,rounding_size=0.08", facecolor="#ffffff", edgecolor="#334155", linewidth=1.2)
        ax.add_patch(rect)
        hdr = mpatches.FancyBboxPatch((x, y + h - 0.34), w, 0.34, boxstyle="round,pad=0.02,rounding_size=0.06", facecolor="#1e3a8a", edgecolor="#1e3a8a")
        ax.add_patch(hdr)
        ax.text(x + w / 2, y + h - 0.17, name, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#ffffff")
        ax.text(x + 0.08, y + h - 0.42, fields, ha="left", va="top", fontsize=7.0, color="#1f2937", family="monospace")

    def link(x1, y1, x2, y2):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color="#64748b", lw=1.1))

    ax.text(5.5, 6.75, "ER-диаграмма базы данных FS Ecology System (11 таблиц)", ha="center", va="center", fontsize=11, fontweight="bold")

    tbl(0.2, 4.7, 2.2, 1.7, "users", "PK id\n   username (UQ)\n   password_hash\n   role (admin/auditor)\n   created_at")
    tbl(3.0, 4.7, 2.3, 1.7, "sources", "PK id\n   path, label\n   device_type\nFK owner_id -> users\n   scanned_at")
    tbl(5.9, 4.7, 2.4, 1.7, "fs_objects", "PK id\nFK source_id -> sources\n   path, name, type\n   size, owner, sha256\n   ctime/mtime/atime")
    tbl(8.7, 4.7, 2.1, 1.7, "retention_rules", "PK id\n   name\n   extension_pattern\n   max_inactive_days\n   action, enabled")

    tbl(0.2, 2.4, 2.2, 1.7, "audit_log", "PK id\nFK user_id -> users\n   action\n   object_type\n   object_id, details\n   timestamp")
    tbl(3.0, 2.4, 2.3, 1.7, "metrics", "PK id\nFK source_id -> sources\n   objects_per_gb\n   slowdown_k, dup_share\n   dark_share, index_val\n   cost_rub, energy_kwh")
    tbl(5.9, 2.4, 2.4, 1.7, "recommendations", "PK id\nFK metrics_id -> metrics\n   category, text\n   expected_gain_mb\n   expected_speedup")
    tbl(8.7, 2.4, 2.1, 1.7, "backups", "PK id\nFK source_id -> sources\n   kind (full/incr)\n   path, checksum\n   verified, parent_id")

    tbl(0.2, 0.2, 3.0, 1.7, "datasets", "PK id\n   name, path\n   total_size, object_count\n   depth, generated\nFK source_id -> sources")
    tbl(3.9, 0.2, 3.1, 1.7, "benchmark_runs", "PK id\nFK dataset_id -> datasets\nFK user_id -> users\n   device, operation, repeats\n   status, median_duration_s\n   median_throughput_mb_s")
    tbl(7.7, 0.2, 3.1, 1.7, "measurements", "PK id\nFK run_id -> benchmark_runs\n   repeat_no\n   duration_s\n   throughput_mb_s\n   objects_per_s")

    link(2.4, 5.5, 3.0, 5.5)   # users -> sources
    link(1.3, 4.7, 1.3, 4.1)   # users -> audit_log
    link(5.3, 5.5, 5.9, 5.5)   # sources -> fs_objects
    link(4.15, 4.7, 4.15, 4.1) # sources -> metrics
    link(5.3, 3.25, 5.9, 3.25) # metrics -> recommendations
    link(5.3, 4.8, 8.7, 3.5)   # sources -> backups
    link(3.0, 4.8, 1.7, 1.9)   # sources -> datasets
    link(3.2, 1.0, 3.9, 1.0)   # datasets -> benchmark_runs
    link(7.0, 1.0, 7.7, 1.0)   # benchmark_runs -> measurements

    fig.tight_layout()
    fig.savefig(OUT_DIR / "fig_er_diagram.png")
    plt.close(fig)


if __name__ == "__main__":
    draw_architecture()
    draw_er_diagram()
    print("Diagrams generated in", OUT_DIR)
