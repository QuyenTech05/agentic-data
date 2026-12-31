from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: SecretStr = SecretStr("postgresql+psycopg://agentic@127.0.0.1:55432/agentic")
    postgres_password: SecretStr | None = None
    app_origin: str = "http://localhost:3000"
    secure_cookies: bool = True
    session_hours: int = Field(default=12, ge=1, le=168)
    demo_password: SecretStr | None = None
    s3_endpoint_url: str = "http://127.0.0.1:59000"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_bucket: str = "agentic-private"
    llm_provider: str = "offline"
    discovery_routing_enabled: bool = True
    schema_cache_ttl_seconds: Literal[0, 60, 120] = 0
    schema_cache_capacity: int = Field(default=256, ge=1, le=10_000)
    chat_limit_mode: Literal["off", "observe", "enforce"] = "off"
    chat_requests_per_minute: int = Field(default=0, ge=0)
    export_requests_per_minute: int = Field(default=0, ge=0)
    chat_concurrent_analyses: int = Field(default=0, ge=0)
    chat_analysis_lease_seconds: int = Field(default=300, ge=180)
    chat_max_model_calls: int = Field(default=0, ge=0)
    chat_max_model_tokens: int = Field(default=0, ge=0)
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    llm_base_url: str = ""
    llm_input_usd_per_million: float | None = None
    llm_output_usd_per_million: float | None = None
    llm_experiment_enabled: bool = False
    llm_experiment_id: UUID | None = None
    llm_experiment_accounts: frozenset[UUID] = frozenset()
    llm_experiment_model_b: str = ""
    llm_experiment_b_percent: int = Field(default=50, ge=1, le=99)
    llm_experiment_b_input_rate: float | None = Field(default=None, ge=0)
    llm_experiment_b_output_rate: float | None = Field(default=None, ge=0)
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_project_id: str = ""
    langfuse_secret_key: SecretStr | None = None
    langfuse_retention_verified: bool = False
    trace_pending_limit: int = Field(default=10_000, ge=1)
    trace_reader_accounts: frozenset[UUID] = frozenset()

    @model_validator(mode="after")
    def experiment_configuration(self):
        if self.llm_experiment_enabled and not (
            self.llm_provider in {"openai", "openai-compatible"} and self.llm_model
            and self.llm_experiment_model_b and self.llm_model != self.llm_experiment_model_b
            and self.llm_experiment_id and self.llm_experiment_accounts
        ):
            raise ValueError("Configure the experiment ID, participating accounts, and two distinct models")
        return self

    def database_dsn(self):
        url = make_url(self.database_url.get_secret_value())
        if self.postgres_password is not None and url.password is None:
            url = url.set(password=self.postgres_password.get_secret_value())
        return url
