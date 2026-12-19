"""Скрипт проведения натурного эксперимента по методике курсовой работы.

Создаёт три тестовых набора одинакового суммарного объёма с разным числом файлов,
выполняет по 3 повтора операций обхода (scan), копирования (copy) и хеширования (hash),
рассчитывает медиану и коэффициент замедления k, сохраняет результаты в БД и JSON,
и строит графики matplotlib для пояснительной записки.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.database import SessionLocal, init_db
from app.models import Dataset, Source, User
from app.security import ensure_default_users
from app.services.benchmark import (
    ABASHIN_REFERENCE,
    compute_slowdown_table,
    generate_dataset,
    start_benchmark,
)
from app.services.inventory import scan_source
from app.services.metrics import calculate_source_metrics


def run_experiment(size_mb: float, counts: list[int], repeats: int, device: str, cleanup: bool):
    init_db()
    db = SessionLocal()
    ensure_default_users(db)
    admin = db.query(User).filter(User.username == "admin").first()

    out_dir = BASE_DIR / "experiment_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    exp_storage = out_dir / "temp_datasets"
    exp_storage.mkdir(parents=True, exist_ok=True)

    created_datasets: list[Dataset] = []
    print(f"=== Старт эксперимента: объём={size_mb} МБ, наборы={counts}, повторов={repeats}, носитель={device} ===")

    for cnt in counts:
        name = f"exp_{int(size_mb)}MB_{cnt}f"
        print(f"[1/3] Генерация набора {name} ({cnt} файлов, {size_mb} МБ)...")
        ds = generate_dataset(
            db,
            name=name,
            total_size_mb=size_mb,
            file_count=cnt,
            depth=2,
            base_dir=exp_storage,
            user_id=admin.id,
        )
        created_datasets.append(ds)

        for op in ("scan", "copy", "hash"):
            print(f"  -> Бенчмарк {op} ({repeats} повтора)...")
            run = start_benchmark(
                db,
                dataset_id=ds.id,
                operation=op,
                device=device,
                repeats=repeats,
                user_id=admin.id,
                sync=True,
            )
            print(
                f"     медиана: {run.median_duration_s:.4f} с | "
                f"{run.median_throughput_mb_s:.2f} МБ/с | {run.median_objects_per_s:.1f} об./с"
            )

    # Инвентаризируем средний набор как источник и рассчитываем метрики экологичности
    mid_ds = created_datasets[len(created_datasets) // 2]
    src = Source(
        label=f"Экспериментальный набор ({mid_ds.object_count} ф.)",
        path=mid_ds.path,
        device_type=device,
        owner_id=admin.id,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    scan_source(db, src, user_id=admin.id, compute_hashes=False)
    metric, _ = calculate_source_metrics(db, src, user_id=admin.id)

    summary = compute_slowdown_table(db)
    payload = {
        "params": {
            "size_mb": size_mb,
            "counts": counts,
            "repeats": repeats,
            "device": device,
        },
        "summary": summary,
        "abashin_reference": ABASHIN_REFERENCE,
        "sample_metric": {
            "objects_per_gb": metric.objects_per_gb,
            "slowdown_k": metric.slowdown_k,
            "toxicity_value": metric.toxicity_value,
            "index_value": metric.index_value,
            "cost_rub_year": metric.cost_rub_year,
            "energy_kwh_year": metric.energy_kwh_year,
        },
    }
    json_path = out_dir / "results.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[2/3] Результаты сохранены в {json_path}")

    # Построение графиков для ПЗ
    _plot_charts(summary, out_dir)
    print(f"[3/3] Графики сохранены в {out_dir}")

    if cleanup:
        shutil.rmtree(exp_storage, ignore_errors=True)
        print("Временные файлы датасетов очищены.")

    db.close()


def _plot_charts(summary: list[dict], out_dir: Path):
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    ops = [("scan", "Обход (os.scandir)", "#0f766e"), ("copy", "Копирование (shutil.copy2)", "#1d4ed8"), ("hash", "Хеширование (SHA-256)", "#b45309")]

    # График 1: Зависимость пропускной способности (МБ/с) от числа файлов
    fig, ax = plt.subplots(figsize=(8.2, 4.6), dpi=180)
    for op_code, op_label, color in ops:
        pts = sorted([r for r in summary if r["operation"] == op_code], key=lambda x: x["object_count"])
        if not pts:
            continue
        xs = [str(p["object_count"]) for p in pts]
        ys = [p["median_throughput_mb_s"] for p in pts]
        ax.plot(xs, ys, marker="o", linewidth=2.2, label=op_label, color=color)
        for x, y in zip(xs, ys):
            ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8.5)
    ax.set_title("Зависимость скорости операций от количества файлов (при фиксированном объёме)", fontsize=11)
    ax.set_xlabel("Количество файлов в наборе, шт.")
    ax.set_ylabel("Медианная пропускная способность, МБ/с")
    ax.grid(True, linestyle="--", alpha=0.45)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "fig_throughput_vs_objects.png")
    plt.close(fig)

    # График 2: Коэффициент замедления k относительно базового набора
    fig, ax = plt.subplots(figsize=(8.2, 4.6), dpi=180)
    counts_unique = sorted({r["object_count"] for r in summary})
    bar_w = 0.25
    x_idx = list(range(len(counts_unique)))
    for i, (op_code, op_label, color) in enumerate(ops):
        pts_map = {r["object_count"]: r["slowdown_k"] for r in summary if r["operation"] == op_code}
        vals = [pts_map.get(c, 0) for c in counts_unique]
        positions = [x + (i - 1) * bar_w for x in x_idx]
        bars = ax.bar(positions, vals, width=bar_w, label=op_label, color=color)
        for b, v in zip(bars, vals):
            if v > 0:
                ax.text(b.get_x() + b.get_width() / 2, v + 0.05, f"{v:.2f}x", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(x_idx)
    ax.set_xticklabels([f"{c:,}".replace(",", " ") + " ф." for c in counts_unique])
    ax.set_title("Коэффициент замедления операций k относительно базового набора", fontsize=11)
    ax.set_ylabel("Коэффициент замедления k (во сколько раз медленнее)")
    ax.grid(True, axis="y", linestyle="--", alpha=0.45)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "fig_slowdown_k.png")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проведение натурного эксперимента FS Ecology System")
    parser.add_argument("--size-mb", type=float, default=200.0, help="Объём каждого набора в МБ")
    parser.add_argument("--counts", type=str, default="1000,10000,50000", help="Количества файлов через запятую")
    parser.add_argument("--repeats", type=int, default=3, help="Количество повторов (медиана)")
    parser.add_argument("--device", type=str, default="SSD (NVMe)", help="Наименование носителя")
    parser.add_argument("--no-cleanup", action="store_true", help="Не удалять временные файлы после эксперимента")
    args = parser.parse_args()

    cnt_list = [int(x.strip()) for x in args.counts.split(",") if x.strip()]
    run_experiment(args.size_mb, cnt_list, args.repeats, args.device, cleanup=not args.no_cleanup)
