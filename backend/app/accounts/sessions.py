"""Signed session tokens (JWT) saying which user a request comes from."""

import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt

from app.core.config import Settings

ALGORITHM = "HS256"
MIN_SECRET = 32


class SessionTokens:
    def __init__(self, settings: Settings) -> None:
        secret = settings.jwt_secret.get_secret_value()
        if secret and len(secret) < MIN_SECRET:
            raise ValueError(f"JWT_SECRET must be at least {MIN_SECRET} characters.")
        self._secret = secret or _stored_secret(settings.data_dir / "jwt_secret")
        self.lifetime = timedelta(days=settings.session_days)

    def issue(self, user_id: uuid.UUID) -> str:
        now = datetime.now(UTC)
        claims = {"sub": str(user_id), "iat": now, "exp": now + self.lifetime}
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def user_of(self, token: str) -> uuid.UUID | None:
        """The user a token was issued to, or None if it cannot be trusted."""
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]}
            )
            return uuid.UUID(claims["sub"])
        except (jwt.InvalidTokenError, ValueError):
            return None


def _stored_secret(path: Path) -> str:
    """A secret made on first run and kept beside the data, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        draft = path.with_name(f"{path.name}.{os.getpid()}")
        with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            file.write(secrets.token_hex(32))
        try:
            os.link(draft, path)  # unlike a rename, never replaces another process's secret
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    return path.read_text().strip()
