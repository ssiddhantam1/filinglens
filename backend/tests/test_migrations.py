from sqlalchemy import select

from app.db.models import DEFAULT_USER_ID, User
from app.db.session import make_session_factory


def test_migrated_database_holds_the_default_user(settings):
    with make_session_factory(settings)() as session:
        ids = session.scalars(select(User.id)).all()

    assert ids == [DEFAULT_USER_ID]
