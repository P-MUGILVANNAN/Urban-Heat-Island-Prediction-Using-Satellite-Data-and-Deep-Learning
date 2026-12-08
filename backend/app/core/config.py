from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Urban Heat Island Prediction System"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    JWT_SECRET_KEY: str = "uhi_dev_secret_key_change_in_production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'uhi_local.db').as_posix()}"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    DATA_DIR: str = str(BASE_DIR / "data")
    ARTIFACTS_DIR: str = str(BASE_DIR / "artifacts")
    MAX_UPLOAD_SIZE_MB: int = 500

    USGS_USERNAME: str = ""
    USGS_TOKEN: str = ""
    COPERNICUS_CLIENT_ID: str = ""
    COPERNICUS_CLIENT_SECRET: str = ""
    CDSAPI_URL: str = "https://cds.climate.copernicus.eu/api"
    CDSAPI_KEY: str = ""

    DEFAULT_DEVICE: str = "auto"
    RANDOM_SEED: int = 42

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def data_path(self) -> Path:
        return Path(self.DATA_DIR)

    @property
    def artifacts_path(self) -> Path:
        return Path(self.ARTIFACTS_DIR)


@lru_cache
def get_settings() -> Settings:
    return Settings()
