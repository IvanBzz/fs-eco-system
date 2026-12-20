import os
import secrets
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
DEMO_MODE = os.getenv("FS_ECO_DEMO_MODE", "true").lower() in ("1", "true", "yes")


def _load_or_create_secret() -> str:
    env_key = os.getenv("SECRET_KEY")
    if env_key:
        return env_key
    key_file = DATA_DIR / ".secret_key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated


SECRET_KEY = _load_or_create_secret()
SESSION_COOKIE_NAME = "fs_eco_session"

# Опциональный белый список корневых каталогов для подключения источников (через ';')
_raw_allowed = os.getenv("FS_ECO_ALLOWED_ROOTS", "").strip()
ALLOWED_SOURCE_ROOTS: list[Path] = [
    Path(p.strip()).resolve() for p in _raw_allowed.split(";") if p.strip()
]


def is_path_allowed(target: Path) -> bool:
    """Проверяет, что путь не выходит за пределы ALLOWED_SOURCE_ROOTS (если заданы)."""
    if not ALLOWED_SOURCE_ROOTS:
        return True
    resolved = target.resolve()
    return any(resolved == root or resolved.is_relative_to(root) for root in ALLOWED_SOURCE_ROOTS)


# Удельные показатели стоимости и энергопотребления по умолчанию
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
