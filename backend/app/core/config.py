
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str

    # Authentication settings
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    AUTH_COOKIE_NAME: str = "handover_access_token"
    AUTH_COOKIE_SECURE: bool = False

    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str
    LLM_TEMPERATURE: float = 0
    LLM_MAX_TOKENS: int = 2500
    LLM_REASONING_EFFORT: str = "low"

    # Agent budgets. The defaults suit Groq's small per-minute limits.
    # Raise them on a paid plan.
    AGENT_CONTEXT_CHARS: int = 12000
    AGENT_PLANNER_STEPS: int = 6
    AGENT_CODER_STEPS: int = 16
    AGENT_REVIEWER_STEPS: int = 4
    AGENT_TESTER_STEPS: int = 10
    AGENT_DEBUGGER_STEPS: int = 5
    AGENT_MAX_RETRIES: int = 2

    SANDBOX_MEMORY: str = "2g"
    SANDBOX_CPUS: float = 2.0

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

    GITHUB_API_URL: str = "https://api.github.com"

    GITHUB_CALLBACK_URL: str = (
        "http://localhost:8000/api/github/callback"
    )

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
