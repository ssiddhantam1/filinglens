import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db.models import DEFAULT_USER_ID, User
from app.db.session import make_session_factory
from app.main import create_app
from tests.fakes import fake_providers


def test_migrated_database_holds_the_default_user(settings):
    with make_session_factory(settings)() as session:
        ids = session.scalars(select(User.id)).all()

    assert ids == [DEFAULT_USER_ID]


def test_a_database_from_before_accounts_upgrades_with_its_records(settings):
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.downgrade(config, "0005")
    names = ("filing", "job", "chunk", "question", "answer", "item")
    values: dict[str, object] = {name: uuid.uuid4() for name in names}
    values |= {"user": DEFAULT_USER_ID, "asked": "Why " * 40, "location": '{"page": 3}'}
    statements = (
        "INSERT INTO filings (id, user_id, name, sha256, path) "
        "VALUES (:filing, :user, 'acme.pdf', 'abc', 'acme.pdf')",
        "INSERT INTO ingestion_jobs (id, user_id, filing_id, status) "
        "VALUES (:job, :user, :filing, 'done')",
        "INSERT INTO chunks (id, user_id, filing_id, position, kind, text, page, bbox) "
        "VALUES (:chunk, :user, :filing, 0, 'text', 'Sales rose.', 3, '{1,2,3,4}')",
        "INSERT INTO messages (id, user_id, role, content, question_id) VALUES "
        "(:question, :user, 'question', :asked, NULL), "
        "(:answer, :user, 'answer', 'Because [1].', :question)",
        "INSERT INTO evidence (id, user_id, message_id, marker, kind, text, location, figures) "
        "VALUES (:item, :user, :answer, 1, 'passage', 'Sales rose.', :location, '[]')",
    )
    with make_session_factory(settings).begin() as session:
        for statement in statements:
            session.execute(text(statement), values)

    command.upgrade(config, "head")

    client = TestClient(create_app(settings, providers=fake_providers()))
    client.post("/auth/register", json={"email": "ana@example.com", "password": "long enough"})
    assert [f["name"] for f in client.get("/filings").json()] == ["acme.pdf"]
    [chunk] = client.get(f"/filings/{values['filing']}/chunks").json()
    assert chunk["text"] == "Sales rose."
    [conversation] = client.get("/conversations").json()
    assert len(conversation["title"]) == 80
    [kept] = client.get(f"/conversations/{conversation['id']}").json()["answers"]
    assert (kept["id"], kept["content"]) == (str(values["answer"]), "Because [1].")
    assert kept["figures"] == []
    assert [c["evidence"]["location"] for c in kept["citations"]] == [{"page": 3}]
