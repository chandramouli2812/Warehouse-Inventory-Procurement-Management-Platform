from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "Warehouse Inventory & Procurement Platform"

    # SQLite by default so the app runs with zero external services.
    # Swap to a postgresql:// URL later (e.g. via .env) with no code changes.
    DATABASE_URL: str = "sqlite:///./warehouse.db"

    JWT_SECRET_KEY: str = "CHANGE_ME_SUPER_SECRET"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Optional: if unreachable, caching/broadcasting features degrade
    # gracefully instead of crashing the app (see redis_client.py).
    REDIS_URL: str = "redis://localhost:6379/0"

    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    LOW_STOCK_CHECK_INTERVAL_MINUTES: int = 30

    class Config:
        env_file = ".env"


settings = Settings()
