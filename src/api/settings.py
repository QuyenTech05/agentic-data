from pydantic import Field, SecretStr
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
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    llm_base_url: str = ""
    llm_input_usd_per_million: float | None = None
    llm_output_usd_per_million: float | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_project_id: str = ""
    langfuse_secret_key: SecretStr | None = None

    def database_dsn(self):
        url = make_url(self.database_url.get_secret_value())
        if self.postgres_password is not None and url.password is None:
            url = url.set(password=self.postgres_password.get_secret_value())
        return url
