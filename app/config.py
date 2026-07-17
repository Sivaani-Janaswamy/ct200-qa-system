from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./ct200.db"
    data_dir: str = "./data"
    llm_provider: str = "groq"
    llm_api_key: str = ""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()