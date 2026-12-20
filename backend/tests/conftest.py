import os

# The unit tests need no database, Docker, LLM or GitHub.
for name, value in {
    "DATABASE_URL": "postgresql+psycopg://x:x@localhost/x",
    "LLM_MODEL": "test",
    "GITHUB_TOKEN_ENCRYPTION_KEY": "x",
    "GITHUB_OAUTH_STATE_SECRET": "x",
}.items():
    os.environ.setdefault(name, value)
