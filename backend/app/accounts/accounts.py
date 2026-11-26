"""Who may sign in. The first account takes over the default user (ADR 0005)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.accounts.passwords import hash_password, password_matches
from app.db.models import DEFAULT_USER_ID, User

# Checked for an unknown email, so that it takes as long to refuse as a wrong password.
_NOBODY = hash_password("no such account")


class EmailTaken(Exception):
    pass


@dataclass(frozen=True)
class Account:
    id: uuid.UUID
    email: str


class Accounts:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def register(self, email: str, password: str) -> Account:
        email, password_hash = _normal(email), hash_password(password)
        try:
            with self._sessions.begin() as session:
                # Everything uploaded before accounts existed belongs to whoever comes first.
                claimed = session.scalar(
                    update(User)
                    .where(User.id == DEFAULT_USER_ID, User.email.is_(None))
                    .values(email=email, password_hash=password_hash)
                    .returning(User.id)
                )
                if claimed:
                    return Account(claimed, email)
                user = User(email=email, password_hash=password_hash)
                session.add(user)
                session.flush()
                return Account(user.id, email)
        except IntegrityError as error:
            raise EmailTaken from error

    def sign_in(self, email: str, password: str) -> Account | None:
        with self._sessions() as session:
            user = session.scalar(select(User).where(User.email == _normal(email)))
        stored = user.password_hash if user and user.password_hash else _NOBODY
        if not password_matches(password, stored) or user is None or user.email is None:
            return None
        return Account(user.id, user.email)

    def find(self, user_id: uuid.UUID) -> Account | None:
        with self._sessions() as session:
            user = session.get(User, user_id)
        return Account(user.id, user.email) if user and user.email else None


def _normal(email: str) -> str:
    return email.strip().lower()
