
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str

    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str
    LLM_TEMPERATURE: float = 0

    GROQ_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    GOOGLE_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None

    GITHUB_TOKEN_ENCRYPTION_KEY: str
    GITHUB_OAUTH_STATE_SECRET: str
    GITHUB_OAUTH_STATE_MAX_AGE: int = 600
    GITHUB_APP_ID: str | None = None
    GITHUB_CLIENT_ID: str | None = None
    GITHUB_CLIENT_SECRET: str | None = None

    GITHUB_SESSION_COOKIE_NAME: str = "handover_github_session"
    GITHUB_SESSION_MAX_AGE: int = 604800

    GITHUB_PRIVATE_KEY_PATH: Path | None = None

    GITHUB_CALLBACK_URL: str = (
        "http://localhost:8000/api/github/callback"
    )

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
