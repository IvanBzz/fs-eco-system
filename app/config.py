import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("FS_ECO_DATA_DIR", BASE_DIR / "data"))
BACKUPS_DIR = Path(os.getenv("FS_ECO_BACKUPS_DIR", BASE_DIR / "backups_storage"))
DATASETS_DIR = Path(os.getenv("FS_ECO_DATASETS_DIR", BASE_DIR / "datasets_storage"))
ARCHIVE_DIR = Path(os.getenv("FS_ECO_ARCHIVE_DIR", DATA_DIR / "archive"))

for _d in (DATA_DIR, BACKUPS_DIR, DATASETS_DIR, ARCHIVE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'fs_eco.db').as_posix()}")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
SECRET_KEY = os.getenv("SECRET_KEY", "fs-eco-secret-key-id23-2-bezuglov-2026")
SESSION_COOKIE_NAME = "fs_eco_session"

# Удельные показатели стоимости и энергопотребления по умолчанию
# Источники обосновываются в ПЗ (средняя стоимость СХД/SSD и потребление дата-центра/накопителя):
# - 24 руб./ГБ/год (согласуется с расчётом В.Г. Абашина ~4 руб./ГБ/год для съёмного HDD и 15–30 руб./ГБ/год для корпоративного/облачного хранения)
# - 0.12 кВт*ч/ГБ/год (удельное энергопотребление активного хранения с учётом PUE=1.4 и репликации)
DEFAULT_COST_PER_GB_YEAR_RUB = float(os.getenv("DEFAULT_COST_PER_GB_YEAR_RUB", "24.0"))
DEFAULT_ENERGY_KWH_PER_GB_YEAR = float(os.getenv("DEFAULT_ENERGY_KWH_PER_GB_YEAR", "0.12"))
DEFAULT_DARK_DAYS = int(os.getenv("DEFAULT_DARK_DAYS", "180"))

# Базовые веса интегрального индекса экологичности (сумма = 1.0)
DEFAULT_WEIGHTS = {
    "w_slowdown": 0.35,   # коэффициент замедления от числа объектов (профильный показатель)
    "w_density": 0.20,    # плотность объектов на 1 ГБ
    "w_dup": 0.20,        # доля дубликатов
    "w_dark": 0.15,       # доля «тёмных данных»
    "w_quality": 0.10,    # доля объектов с проблемами качества/метаданных
}
