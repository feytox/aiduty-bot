from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class ModelSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    llm_api_key: SecretStr
    llm_base_url: str
    llm_timeout_seconds: float = 120
    llm_max_retries: int = Field(default=5, ge=0)
    llm_cost_currency: str = "RUB"

    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "http://localhost:3000"
    langfuse_public_url: str


class AgentSettings(ModelSettings):
    model_cheap: str
    model_strong: str
    kubeconfig: Path = Path.home() / ".kube" / "config"
    toolbox_namespace: str = "aiduty"
    toolbox_pod: str = "toolbox-0"
    investigation_model_calls: int = Field(default=15, ge=1)


class Settings(AgentSettings):
    database_url: str
    alertmanager_token: SecretStr

    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: int | None = None
    telegram_allowed_user_ids: Annotated[frozenset[int], NoDecode] = frozenset()

    @field_validator("telegram_allowed_user_ids", mode="before")
    @classmethod
    def split_user_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return {int(item) for item in value.split(",") if item.strip()}
        return value
