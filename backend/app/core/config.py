from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator
from pydantic import SecretStr


class Settings(BaseSettings):
    app_name: str = "Intelligent Centralized Placement Coordination and Student Data Management System"
    environment: str = "development"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_url: str = "postgresql+psycopg://placement:placement_dev@localhost:5433/placement"
    jwt_secret: str = "development-only-change-this-secret"
    jwt_expire_minutes: int = 30
    frontend_origins: str = "http://localhost:5173,http://localhost:5174"
    upload_dir: str = "./uploads"
    max_upload_mb: int = 10
    email_mode: str = "preview"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_tls_mode: str = "none"
    smtp_timeout_seconds: int = 10
    smtp_from_email: str = "placement@localhost"
    student_portal_url: str = "http://localhost:5173/login"
    invitation_encryption_key: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def validate_production_secret(self):
        if self.environment.lower() not in {"development", "test"} and (
            len(self.jwt_secret) < 32 or "replace-with" in self.jwt_secret.lower()
            or self.jwt_secret == "development-only-change-this-secret"
        ):
            raise ValueError("Set JWT_SECRET to a unique random value of at least 32 characters outside development.")
        return self

    @model_validator(mode="after")
    def validate_email_settings(self):
        if self.email_mode not in {"preview", "smtp"}:
            raise ValueError("EMAIL_MODE must be preview or smtp")
        if self.smtp_tls_mode not in {"none", "starttls", "ssl"}:
            raise ValueError("SMTP_TLS_MODE must be none, starttls, or ssl")
        if not 1 <= self.smtp_port <= 65535:
            raise ValueError("SMTP_PORT must be a valid TCP port")
        if not 1 <= self.smtp_timeout_seconds <= 120:
            raise ValueError("SMTP_TIMEOUT_SECONDS must be between 1 and 120")
        if self.email_mode == "preview" and self.smtp_host.casefold() not in {
            "localhost", "127.0.0.1", "::1", "mailpit"
        }:
            raise ValueError("Preview email mode may connect only to localhost or Mailpit")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origins.split(",") if origin.strip()]


settings = Settings()
