import uuid

from app.db.models import DEFAULT_USER_ID


def current_user() -> uuid.UUID:
    """The user making the request. Fixed until authentication arrives (ADR 0005)."""
    return DEFAULT_USER_ID
