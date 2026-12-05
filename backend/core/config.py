from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///./tesschain.db"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "./storage-data"
    cors_origins: str = "http://localhost:3000"
    app_name: str = "TessChain API"
    app_version: str = "1.0.0"

settings = Settings()
