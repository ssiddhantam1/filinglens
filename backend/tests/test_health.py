from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_ok_when_database_answers(settings):
    client = TestClient(create_app(settings))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_reports_unavailable_database(settings):
    broken = settings.model_copy(
        update={"database_url": "postgresql+psycopg://localhost:1/nothing"}
    )

    response = TestClient(create_app(broken)).get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unreachable"}
