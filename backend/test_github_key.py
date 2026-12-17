
from pathlib import Path

from app.core.config import settings


def test_github_private_key():
    if not settings.GITHUB_PRIVATE_KEY_PATH:
        print("ERROR: Private key path is not configured.")
        return

    key_path = Path(settings.GITHUB_PRIVATE_KEY_PATH)

    if not key_path.is_absolute():
        key_path = Path.cwd() / key_path

    if not key_path.exists():
        print("ERROR: Private key file not found.")
        print("Expected location:", key_path)
        return

    key_content = key_path.read_text(encoding="utf-8")

    if not key_content.startswith("-----BEGIN"):
        print("ERROR: Private key file format looks incorrect.")
        return

    print("SUCCESS: Private key file exists.")
    print("SUCCESS: Private key file is readable.")
    print("Private key content has not been displayed.")


if __name__ == "__main__":
    test_github_private_key()
