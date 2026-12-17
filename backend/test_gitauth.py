
from app.integration.github.token_crypto import (
    encrypt_github_token,
    decrypt_github_token,
)


def test_token_encryption():
    original_token = "test_github_token_123"

    encrypted = encrypt_github_token(original_token)
    decrypted = decrypt_github_token(encrypted)

    assert encrypted != original_token
    assert decrypted == original_token

    print("SUCCESS: GitHub token encrypted.")
    print("SUCCESS: GitHub token decrypted.")
    print("SUCCESS: Original token was recovered.")


if __name__ == "__main__":
    test_token_encryption()
