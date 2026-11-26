import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app.db.models import DEFAULT_USER_ID, User
from app.db.session import make_session_factory
from app.main import create_app
from tests.fakes import fake_providers, signed_in


def test_migrated_database_holds_the_default_user(settings):
    with make_session_factory(settings)() as session:
        ids = session.scalars(select(User.id)).all()

    assert ids == [DEFAULT_USER_ID]


def test_questions_asked_before_conversations_each_become_one(settings):
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.downgrade(config, "0006")
    question, answer = uuid.uuid4(), uuid.uuid4()
    sessions = make_session_factory(settings)
    with sessions.begin() as session:
        session.execute(
            text(
                "INSERT INTO messages (id, user_id, role, content, question_id) VALUES "
                "(:question, :user, 'question', :asked, NULL), "
                "(:answer, :user, 'answer', 'Because.', :question)"
            ),
            {
                "question": question,
                "answer": answer,
                "user": DEFAULT_USER_ID,
                "asked": "Why " * 40,
            },
        )

    command.upgrade(config, "head")

    client = signed_in(create_app(settings, providers=fake_providers()))
    [conversation] = client.get("/conversations").json()
    assert len(conversation["title"]) == 80
    [kept] = client.get(f"/conversations/{conversation['id']}").json()["answers"]
    assert (kept["id"], kept["content"]) == (str(answer), "Because.")
    assert kept["figures"] == [] and kept["citations"] == []
