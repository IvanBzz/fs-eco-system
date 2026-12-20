"""Снятие HD-скриншотов всех экранов работающего FS Lab v2.0 через Playwright."""

import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from playwright.sync_api import sync_playwright

from app.database import SessionLocal, init_db
from app.models import Backup, RetentionRule, Source, User
from app.security import ensure_default_users
from app.services.backup import create_backup

OUT_DIR = BASE_DIR / "experiment_results" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def seed_demo_artifacts():
    init_db()
    db = SessionLocal()
    ensure_default_users(db)
    admin = db.query(User).filter(User.username == "admin").first()
    src = db.query(Source).order_by(Source.id.desc()).first()
    if src and db.query(Backup).count() == 0:
        create_backup(db, src, kind="full", user_id=admin.id)
    if db.query(RetentionRule).count() == 0:
        db.add(
            RetentionRule(
                name="Архивация старых логов и временных файлов",
                extension_pattern=".log,.tmp,.bak",
                max_inactive_days=180,
                action="archive",
                enabled=True,
            )
        )
        db.commit()
    db.close()


def capture_all(base_url: str = "http://127.0.0.1:8000"):
    seed_demo_artifacts()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = context.new_page()

        # 1. Страница входа
        page.goto(f"{base_url}/login", wait_until="networkidle")
        time.sleep(0.4)
        page.screenshot(path=str(OUT_DIR / "screen_01_login.png"))

        # Авторизация под admin
        page.fill('input[name="username"]', "admin")
        page.fill('input[name="password"]', "admin123")
        page.click('button[type="submit"]')
        page.wait_for_url(f"{base_url}/", timeout=10000)
        page.wait_for_load_state("networkidle")
        time.sleep(0.8)

        # 2. Экран 1: Карта хранилища (Светлая тема)
        page.screenshot(path=str(OUT_DIR / "screen_02_explorer.png"))

        # 3. Экран 2: I/O Лаборатория
        page.click('button[data-view="benchmark"]')
        time.sleep(0.8)
        page.screenshot(path=str(OUT_DIR / "screen_03_benchmark.png"))

        # 4. Экран 3: Оптимизация и TCO
        page.click('button[data-view="health"]')
        time.sleep(0.6)
        page.screenshot(path=str(OUT_DIR / "screen_04_health.png"))

        # 5. Экран 4: Снимки и аудит
        page.click('button[data-view="snapshots"]')
        time.sleep(0.6)
        page.screenshot(path=str(OUT_DIR / "screen_05_snapshots.png"))

        # 6. Тёмная тема на «Карте хранилища»
        page.click('button[data-view="explorer"]')
        page.click("#btnTheme")
        time.sleep(0.6)
        page.screenshot(path=str(OUT_DIR / "screen_06_dark.png"))

        browser.close()
    print("Screenshots saved to", OUT_DIR)


if __name__ == "__main__":
    capture_all()
