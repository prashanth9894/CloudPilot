from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")
    postgres_password: SecretStr = Field(min_length=1)
    postgres_host: str = "db"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "cloudpilot"
    postgres_user: str = "cloudpilot"
    redis_url: str = "redis://redis:6379/0"

    web_origin: str = Field(
        default="http://127.0.0.1:3100",
        pattern=r"^(https://[A-Za-z0-9.-]+|http://(localhost|127\.0\.0\.1))(:[0-9]{1,5})?$",
    )
    variable_key: SecretStr = SecretStr("")
    github_app_id: str = ""
    github_private_key: SecretStr = SecretStr("")
    github_webhook_secret: SecretStr = SecretStr("")
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    builder_url: str = ""
    builder_token: SecretStr = SecretStr("")
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

    @property
    def github_oauth_enabled(self) -> bool:
        return bool(
            (
                self.github_client_id.strip()
                or (
                    self.github_app_id.strip()
                    and self.github_private_key.get_secret_value().strip()
                )
            )
            and self.github_client_secret.get_secret_value().strip()
            and self.variable_key.get_secret_value().strip()
        )

    @property
    def github_callback_url(self) -> str:
        return self.web_origin + "/api/auth/github/callback"

    @property
    def builder_enabled(self) -> bool:
        return bool(self.builder_url.strip() and self.builder_token.get_secret_value().strip())

    @property
    def google_enabled(self) -> bool:
        return bool(
            self.google_client_id.strip() and self.google_client_secret.get_secret_value().strip()
        )

    @property
    def callback_url(self) -> str:
        return self.web_origin + "/api/auth/callback"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
