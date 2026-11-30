from functools import cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_api_key: SecretStr
    llm_base_url: str
    model_cheap: str
    model_strong: str


@cache
def get_settings() -> Settings:
    return Settings()
