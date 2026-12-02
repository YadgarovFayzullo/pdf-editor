from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SECRET_KEY = "dev-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/pdf_editor"
    secret_key: str = DEFAULT_SECRET_KEY
    storage: Literal["local", "r2"] = "local"
    local_storage_dir: Path = Path("./data/storage")
    r2_endpoint: str | None = None
    r2_bucket: str | None = None
    r2_access_key: str | None = None
    r2_secret_key: str | None = None
    pdf_workers: int = 2  # 0 = run in-process (tests)
    pdf_task_timeout_seconds: float = 90
    work_dir: Path = Path("./data/work")
    work_dir_max_mb: int = 2048  # копии сверх лимита вытесняются (LRU), скачиваются заново
    cookie_secure: bool = True
    public_base_url: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
