"""Расчёт 4 групп метрик, интегрального индекса экологичности, токсичности и рекомендаций."""

import json
import math
from typing import Optional

from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_COST_PER_GB_YEAR_RUB,
    DEFAULT_DARK_DAYS,
    DEFAULT_ENERGY_KWH_PER_GB_YEAR,
    DEFAULT_WEIGHTS,
)
from app.models import FSObject, Metric, Recommendation, Source
from app.services.audit import log_action
from app.services.benchmark import compute_slowdown_table
from app.services.redundancy import analyze_redundancy


def _normalize_slowdown(k: float) -> float:
    """Нормирует коэффициент замедления k >= 1 в шкалу токсичности [0, 1].
    При k = 1.0 -> 0.0; при k = 2.0 -> 0.35; при k >= 5.0 -> ~0.9–1.0.
    """
    if k <= 1.0:
        return 0.0
    return min(1.0, math.log(k) / math.log(5.0))


def _normalize_density(objects_per_gb: float) -> float:
    """Нормирует плотность объектов на 1 ГБ в шкалу токсичности [0, 1].
    Опорная точка: 1000 obj/ГБ ~ 0.35; 50 000 obj/ГБ ~ 1.0 (по логарифмической шкале).
    """
    if objects_per_gb <= 10.0:
        return 0.0
    return min(1.0, math.log10(objects_per_gb / 10.0) / math.log10(5000.0))


def calculate_source_metrics(
    db: Session,
    source: Source,
    user_id: Optional[int] = None,
    dark_days: int = DEFAULT_DARK_DAYS,
    cost_per_gb_year: float = DEFAULT_COST_PER_GB_YEAR_RUB,
    energy_kwh_per_gb_year: float = DEFAULT_ENERGY_KWH_PER_GB_YEAR,
    weights: Optional[dict[str, float]] = None,
) -> tuple[Metric, dict]:
    """Вычисляет все метрики экологичности, интегральный индекс, стоимость/энергопотребление и рекомендации."""
    red = analyze_redundancy(db, source.id, dark_days=dark_days)
    total_objects = db.query(FSObject).filter(FSObject.source_id == source.id).count()
    total_bytes = red["total_bytes"]
    size_gb = max(total_bytes / (1024 ** 3), 1e-6)
    objects_per_gb = round(total_objects / size_gb, 2) if total_objects > 0 else 0.0

    # Оцениваем коэффициент замедления k из последних бенчмарков (или моделируем по плотности объектов)
    slowdown_rows = compute_slowdown_table(db)
    copy_rows = [r for r in slowdown_rows if r["operation"] == "copy"]
    if copy_rows:
        # Берём ближайший по плотности objects_per_gb прогон
        closest = min(copy_rows, key=lambda r: abs(r["objects_per_gb"] - objects_per_gb))
        slowdown_k = float(closest["slowdown_k"])
    else:
        # Эмпирическая аппроксимация при отсутствии бенчмарков
        slowdown_k = round(1.0 + 0.45 * math.log10(max(1.0, objects_per_gb / 500.0)), 3) if objects_per_gb > 500 else 1.0

    w = dict(DEFAULT_WEIGHTS)
    if weights:
        w.update(weights)
    w_sum = sum(w.values()) or 1.0
    w = {k: round(v / w_sum, 4) for k, v in w.items()}

    # Нормированные компоненты токсичности в [0, 1] (модель В.Г. Абашина, п. 2.1)
    t_slowdown = _normalize_slowdown(slowdown_k)
    t_density = _normalize_density(objects_per_gb)
    t_dup = min(1.0, red["dup_share"])
    t_dark = min(1.0, red["dark_share"])
    t_quality = min(1.0, red["quality_issues_share"])

    toxicity = round(
        w["w_slowdown"] * t_slowdown
        + w["w_density"] * t_density
        + w["w_dup"] * t_dup
        + w["w_dark"] * t_dark
        + w["w_quality"] * t_quality,
        4,
    )
    toxicity = max(0.0, min(1.0, toxicity))
    eco_index = round((1.0 - toxicity) * 100.0, 2)

    # Расчёт стоимости хранения и энергопотребления (кВт*ч/год) без двойного учёта дубликатов и «тёмных данных»
    actual_gb = total_bytes / (1024 ** 3)
    excess_gb = min(actual_gb, red["reclaimable_total_bytes"] / (1024 ** 3))
    cost_rub = round(actual_gb * cost_per_gb_year, 2)
    energy_kwh = round(actual_gb * energy_kwh_per_gb_year, 4)
    excess_cost = round(excess_gb * cost_per_gb_year, 2)
    excess_energy = round(excess_gb * energy_kwh_per_gb_year, 4)

    metric = Metric(
        source_id=source.id,
        total_objects=total_objects,
        total_size_bytes=total_bytes,
        objects_per_gb=objects_per_gb,
        slowdown_k=slowdown_k,
        dup_share=red["dup_share"],
        dark_share=red["dark_share"],
        quality_issues_share=red["quality_issues_share"],
        index_value=eco_index,
        toxicity_value=toxicity,
        weights_json=json.dumps(w, ensure_ascii=False),
        cost_rub_year=cost_rub,
        energy_kwh_year=energy_kwh,
        excess_cost_rub_year=excess_cost,
        excess_energy_kwh_year=excess_energy,
    )
    db.add(metric)
    db.commit()
    db.refresh(metric)

    # Генерация практических рекомендаций с прогнозом эффекта
    recs: list[Recommendation] = []
    if objects_per_gb > 1500:
        est_speedup = round(max(1.25, slowdown_k * 0.85), 2)
        recs.append(
            Recommendation(
                metrics_id=metric.id,
                category="packing",
                text=(
                    f"Высокая плотность мелких объектов ({objects_per_gb:.0f} об./ГБ, замедление k={slowdown_k:.2f}). "
                    "Рекомендуется агрегировать мелкие редко изменяемые файлы в контейнеры (tar/zip без сжатия или squashfs)."
                ),
                expected_gain_mb=int(total_bytes * 0.05 / (1024 * 1024)),
                expected_speedup=est_speedup,
            )
        )
    if red["dup_excess_bytes"] > 0:
        gain_mb = max(1, int(red["dup_excess_bytes"] / (1024 * 1024)))
        recs.append(
            Recommendation(
                metrics_id=metric.id,
                category="dedup",
                text=(
                    f"Обнаружено {red['dup_excess_count']} избыточных копий ({red['dup_share']*100:.1f}% объёма). "
                    "Рекомендуется дедупликация по SHA-256 или замена копий жёсткими ссылками."
                ),
                expected_gain_mb=gain_mb,
                expected_speedup=round(1.0 + red["dup_share"] * 0.5, 2),
            )
        )
    if red["dark_bytes"] > 0:
        gain_mb = max(1, int(red["dark_bytes"] / (1024 * 1024)))
        recs.append(
            Recommendation(
                metrics_id=metric.id,
                category="dark_data",
                text=(
                    f"Выявлено {red['dark_count']} «тёмных» файлов без обращений более {dark_days} дней "
                    f"({red['dark_share']*100:.1f}% объёма). Переведите их в холодный архив по политике retention."
                ),
                expected_gain_mb=gain_mb,
                expected_speedup=round(1.0 + red["dark_share"] * 0.4, 2),
            )
        )
    if red["quality_issues_count"] > 0:
        recs.append(
            Recommendation(
                metrics_id=metric.id,
                category="quality",
                text=(
                    f"Найдено {red['quality_issues_count']} объектов с дефектами качества (нулевой размер или неполные метаданные). "
                    "Проведите очистку пустых файлов-заглушек."
                ),
                expected_gain_mb=0,
                expected_speedup=1.05,
            )
        )
    if not recs:
        recs.append(
            Recommendation(
                metrics_id=metric.id,
                category="ok",
                text="Структура хранилища соответствует экологичным параметрам. Поддерживайте регулярный аудит и retention.",
                expected_gain_mb=0,
                expected_speedup=1.0,
            )
        )

    db.add_all(recs)
    db.commit()

    log_action(
        db,
        user_id,
        "calculate_metrics",
        "metric",
        metric.id,
        f"Индекс={eco_index}, токсичность={toxicity}, плотность={objects_per_gb} об./ГБ",
    )
    return metric, red
