from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ProviderUsage
from app.providers.base import BudgetExhausted


class DailyBudget:
    """A Provider's free usage per UTC day, kept in Postgres."""

    def __init__(self, sessions: sessionmaker[Session], provider: str, limit: float) -> None:
        self._sessions, self._provider, self._limit = sessions, provider, limit

    def spend(self, amount: float) -> None:
        """Records the usage before it happens, or raises if it would not fit today."""
        day = datetime.now(UTC).date()
        with self._sessions.begin() as session:
            session.execute(
                insert(ProviderUsage)
                .values(provider=self._provider, day=day, used=0)
                .on_conflict_do_nothing()
            )
            usage = session.get_one(ProviderUsage, (self._provider, day), with_for_update=True)
            if usage.used + amount > self._limit:
                raise BudgetExhausted(
                    f"Today's free {self._provider.title()} budget is used up. "
                    "It resets at midnight UTC."
                )
            usage.used += amount
