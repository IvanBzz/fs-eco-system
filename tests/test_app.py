"""Модульные и интеграционные тесты FS Ecology System (pytest)."""

import os
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="fs_eco_pytest_"))
os.environ["FS_ECO_DATA_DIR"] = str(_TEST_ROOT / "data")
os.environ["FS_ECO_BACKUPS_DIR"] = str(_TEST_ROOT / "backups")
os.environ["FS_ECO_DATASETS_DIR"] = str(_TEST_ROOT / "datasets")
os.environ["FS_ECO_ARCHIVE_DIR"] = str(_TEST_ROOT / "archive")
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_ROOT / 'data' / 'test.db').as_posix()}"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import Backup, RetentionRule, Source, User
from app.security import ensure_default_users, hash_password, verify_password
from app.services.backup import _extract_archive_safe, create_backup, restore_backup, verify_backup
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
    assert h1 != h2
    assert verify_password("secret123", h1)
    assert not verify_password("wrong", h1)


def test_inventory_duplicates_dark_no_double_count(tmp_path: Path):
    # Создаём старый дубликат — он одновременно и дубликат, и «тёмный» файл (проверяем отсутствие двойного учёта)
    f1 = tmp_path / "report_v1.txt"
    f2 = tmp_path / "report_v2.txt"
    f1.write_bytes(b"hello ecology " * 500)
    f2.write_bytes(b"hello ecology " * 500)
    old_ts = (datetime.now() - timedelta(days=300)).timestamp()
    os.utime(f2, (old_ts, old_ts))
    (tmp_path / "empty.tmp").write_bytes(b"")

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    src = Source(label="TestDir", path=str(tmp_path), device_type="SSD", owner_id=admin.id)
    db.add(src)
    db.commit()
    db.refresh(src)

    res = scan_source(db, src, user_id=admin.id, compute_hashes=True)
    assert res["files_count"] == 3

    red = analyze_redundancy(db, src.id, dark_days=180)
    assert red["dup_excess_count"] == 1
    assert red["dark_count"] == 1
    assert len(red["version_groups"]) == 1
    # Без двойного учёта: reclaimable_total_bytes == размер одного файла f2 (а не 2*f2)
    assert red["reclaimable_total_bytes"] == f2.stat().st_size

    metric, _ = calculate_source_metrics(db, src, user_id=admin.id, dark_days=180)
    assert 0.0 <= metric.toxicity_value <= 1.0
    assert 0.0 <= metric.index_value <= 100.0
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


def test_incremental_backup_chain_restore_and_zip_slip(tmp_path: Path):
    src_dir = tmp_path / "src"
    restore_dir = tmp_path / "restored"
    src_dir.mkdir()
    base_file = src_dir / "base.txt"
    base_file.write_text("base content", encoding="utf-8")
    past_ts = time.time() - 10
    os.utime(base_file, (past_ts, past_ts))

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    src = Source(label="BackupSrc", path=str(src_dir), device_type="SSD", owner_id=admin.id)
    db.add(src)
    db.commit()
    db.refresh(src)

    b_full = create_backup(db, src, kind="full", user_id=admin.id)
    assert b_full.files_count == 1
    assert verify_backup(db, b_full, user_id=admin.id) is True

    # Добавляем второй файл после полной копии
    time.sleep(0.05)
    (src_dir / "delta.txt").write_text("delta content", encoding="utf-8")
    future_ts = time.time() + 2
    os.utime(src_dir / "delta.txt", (future_ts, future_ts))

    b_inc = create_backup(db, src, kind="incremental", user_id=admin.id)
    assert b_inc.kind == "incremental"
    assert b_inc.parent_backup_id == b_full.id
    assert b_inc.files_count == 1

    # Восстановление из инкрементальной копии в пустой каталог должно восстановить ОБА файла по цепочке
    rest = restore_backup(db, b_inc, target_dir=str(restore_dir), user_id=admin.id)
    assert rest["chain_length"] == 2
    assert (restore_dir / "base.txt").read_text(encoding="utf-8") == "base content"
    assert (restore_dir / "delta.txt").read_text(encoding="utf-8") == "delta content"

    # Проверка защиты от Zip Slip
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    with pytest.raises(ValueError, match="Zip Slip"):
        _extract_archive_safe(str(evil_zip), tmp_path / "safe_dest")
    db.close()


def test_retention_source_isolation_and_confirm(tmp_path: Path):
    d1, d2 = tmp_path / "s1", tmp_path / "s2"
    d1.mkdir()
    d2.mkdir()
    f1 = d1 / "old1.log"
    f2 = d2 / "old2.log"
    f1.write_text("s1", encoding="utf-8")
    f2.write_text("s2", encoding="utf-8")
    old_ts = (datetime.now() - timedelta(days=250)).timestamp()
    os.utime(f1, (old_ts, old_ts))
    os.utime(f2, (old_ts, old_ts))

    db = SessionLocal()
    admin = db.query(User).filter(User.username == "admin").first()
    s1 = Source(label="S1", path=str(d1), device_type="SSD", owner_id=admin.id)
    s2 = Source(label="S2", path=str(d2), device_type="SSD", owner_id=admin.id)
    db.add_all([s1, s2])
    db.commit()
    db.refresh(s1)
    db.refresh(s2)
    scan_source(db, s1, user_id=admin.id, compute_hashes=False)
    scan_source(db, s2, user_id=admin.id, compute_hashes=False)

    rule_del = RetentionRule(name="DelOld", extension_pattern=".log", max_inactive_days=180, action="delete")
    db.add(rule_del)
    db.commit()

    with pytest.raises(ValueError):
        apply_retention_rule(db, rule_del, source_id=s1.id, confirmed=False, user_id=admin.id)

    # Применяем только к s1 — файл в s2 должен остаться нетронутым
    res = apply_retention_rule(db, rule_del, source_id=s1.id, confirmed=True, user_id=admin.id)
    assert res["processed"] == 1
    assert not f1.exists()
    assert f2.exists()
    db.close()


def test_web_auth_rbac_search_without_422_and_errors():
    with TestClient(app) as client:
        r = client.get("/", follow_redirects=False)
        assert r.status_code == 303

        r_about = client.get("/about")
        assert r_about.status_code == 200
        assert "Безуглов Иван Владимирович" in r_about.text

        r_404 = client.get("/non-existent-route-xyz")
        assert r_404.status_code == 404

        # Аудитор не имеет доступа к /admin/users (403)
        client.post("/login", data={"username": "auditor", "password": "auditor123"}, follow_redirects=False)
        assert client.get("/admin/users").status_code == 403

        # Поиск с пустыми числовыми полями не вызывает 422
        r_search = client.get("/objects?source_id=&q=&obj_type=&min_size=&sort_by=name&order=asc")
        assert r_search.status_code == 200

        # Админ имеет доступ к /admin/users (200)
        client.post("/logout")
        client.post("/login", data={"username": "admin", "password": "admin123"}, follow_redirects=False)
        assert client.get("/admin/users").status_code == 200
