"""Модульные и интеграционные тесты FS Ecology System (pytest)."""

import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FSObject, RetentionRule, Source, User
from app.security import ensure_default_users, hash_password, verify_password
from app.services.backup import create_backup, restore_backup, verify_backup
from app.services.benchmark import compute_slowdown_table, generate_dataset, start_benchmark
from app.services.inventory import scan_source
from app.services.metrics import calculate_source_metrics
from app.services.redundancy import analyze_redundancy
from app.services.retention import apply_retention_rule


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    ensure_default_users(db)
    db.close()
    yield


def test_bcrypt_password_hashing():
    h1 = hash_password("secret123")
    h2 = hash_password("secret123")
    assert h1 != "secret123"
    assert h1 != h2  # уникальная соль
    assert verify_password("secret123", h1)
    assert not verify_password("wrong", h1)


def test_inventory_duplicates_and_metrics(tmp_path: Path):
    # Создаём тестовый каталог с дубликатом, «тёмным» файлом и пустым файлом
    (tmp_path / "a.txt").write_bytes(b"hello ecology " * 500)
    (tmp_path / "a_copy.txt").write_bytes(b"hello ecology " * 500)  # дубликат
    old_file = tmp_path / "archive_old.log"
    old_file.write_bytes(b"old log line\n" * 400)
    old_ts = (datetime.utcnow() - timedelta(days=300)).timestamp()
    os.utime(old_file, (old_ts, old_ts))
    (tmp_path / "empty.tmp").write_bytes(b"")  # дефект качества

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    src = Source(label="TestDir", path=str(tmp_path), device_type="SSD", owner_id=admin.id)
    db.add(src)
    db.commit()
    db.refresh(src)

    res = scan_source(db, src, user_id=admin.id, compute_hashes=True)
    assert res["files_count"] == 4

    red = analyze_redundancy(db, src.id, dark_days=180)
    assert red["dup_excess_count"] == 1
    assert red["dark_count"] == 1
    assert red["quality_issues_count"] >= 1

    metric, _ = calculate_source_metrics(db, src, user_id=admin.id, dark_days=180)
    assert 0.0 <= metric.toxicity_value <= 1.0
    assert 0.0 <= metric.index_value <= 100.0
    assert metric.cost_rub_year >= 0.0
    assert metric.energy_kwh_year >= 0.0
    db.close()


def test_benchmark_and_slowdown(tmp_path: Path):
    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    ds1 = generate_dataset(db, "small_10", total_size_mb=0.5, file_count=10, depth=1, base_dir=tmp_path, user_id=admin.id)
    ds2 = generate_dataset(db, "small_100", total_size_mb=0.5, file_count=100, depth=2, base_dir=tmp_path, user_id=admin.id)

    for ds in (ds1, ds2):
        for op in ("scan", "copy", "hash"):
            run = start_benchmark(db, ds.id, operation=op, device="SSD", repeats=2, user_id=admin.id, sync=True)
            assert run.status == "completed"
            assert run.median_duration_s > 0
            assert run.median_throughput_mb_s > 0

    summary = compute_slowdown_table(db)
    assert len(summary) == 6
    db.close()


def test_backup_verify_and_restore(tmp_path: Path):
    src_dir = tmp_path / "src"
    restore_dir = tmp_path / "restored"
    src_dir.mkdir()
    (src_dir / "doc1.txt").write_text("important data", encoding="utf-8")

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    src = Source(label="BackupSrc", path=str(src_dir), device_type="SSD", owner_id=admin.id)
    db.add(src)
    db.commit()
    db.refresh(src)

    b_full = create_backup(db, src, kind="full", user_id=admin.id)
    assert b_full.kind == "full"
    assert b_full.files_count == 1
    assert verify_backup(db, b_full, user_id=admin.id) is True

    rest = restore_backup(db, b_full, target_dir=str(restore_dir), user_id=admin.id)
    assert rest["restored_count"] == 1
    assert (restore_dir / "doc1.txt").read_text(encoding="utf-8") == "important data"
    db.close()


def test_retention_rule_archive_and_delete_requires_confirm(tmp_path: Path):
    old_f = tmp_path / "stale.log"
    old_f.write_text("stale", encoding="utf-8")
    old_ts = (datetime.utcnow() - timedelta(days=250)).timestamp()
    os.utime(old_f, (old_ts, old_ts))

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    src = Source(label="RetSrc", path=str(tmp_path), device_type="SSD", owner_id=admin.id)
    db.add(src)
    db.commit()
    db.refresh(src)
    scan_source(db, src, user_id=admin.id, compute_hashes=False)

    rule_del = RetentionRule(name="DelOld", extension_pattern=".log", max_inactive_days=180, action="delete")
    db.add(rule_del)
    db.commit()

    with pytest.raises(ValueError):
        apply_retention_rule(db, rule_del, source_id=src.id, confirmed=False, user_id=admin.id)

    res = apply_retention_rule(db, rule_del, source_id=src.id, confirmed=True, user_id=admin.id)
    assert res["processed"] == 1
    assert not old_f.exists()
    db.close()


def test_web_auth_rbac_and_error_pages():
    with TestClient(app) as client:
        # Неавторизованный доступ к / перенаправляет на /login
        r = client.get("/", follow_redirects=False)
        assert r.status_code == 303

        # Страница «Об авторе» доступна
        r_about = client.get("/about")
        assert r_about.status_code == 200
        assert "Безуглов Иван Владимирович" in r_about.text

        # Страница 404 возвращает дружелюбную ошибку
        r_404 = client.get("/non-existent-route-xyz")
        assert r_404.status_code == 404
        assert "Страница не найдена" in r_404.text

        # Вход под аудитором -> нет доступа к /admin/users (403)
        r_login = client.post("/login", data={"username": "auditor", "password": "auditor123"}, follow_redirects=False)
        assert r_login.status_code == 303
        r_forbid = client.get("/admin/users")
        assert r_forbid.status_code == 403

        # Вход под админом -> доступ к /admin/users открыт (200)
        client.post("/logout")
        client.post("/login", data={"username": "admin", "password": "admin123"}, follow_redirects=False)
        r_users = client.get("/admin/users")
        assert r_users.status_code == 200
        assert "admin" in r_users.text
