import uuid
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.users import current_user
from app.db.models import Filing, IngestionJob, User
from app.db.session import make_session_factory
from app.ingestion.blocks import TextBlock
from app.main import create_app
from tests.fakes import PDF_BYTES, FakeParser, fake_providers, signed_in


def upload(client: TestClient, content: bytes = PDF_BYTES, name: str = "acme-2019.pdf"):
    return client.post("/filings", files={"file": (name, content, "application/pdf")})


def client_for(settings, parser=None) -> TestClient:
    app = create_app(settings, parser=parser or FakeParser(), providers=fake_providers())
    return signed_in(app)


def test_uploading_a_filing_runs_an_ingestion_job_to_done(settings):
    client = client_for(settings)

    response = upload(client)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    job = client.get(f"/jobs/{response.json()['job_id']}").json()
    assert (job["status"], job["error"]) == ("done", None)
    assert job["filing_id"] == response.json()["filing_id"]
    [filing] = client.get("/filings").json()
    assert (filing["name"], filing["status"]) == ("acme-2019.pdf", "done")


def test_a_finished_job_leaves_chunks_with_page_and_bounding_box(settings):
    client = client_for(settings)

    filing_id = upload(client).json()["filing_id"]

    assert client.get(f"/filings/{filing_id}/chunks").json() == [
        {
            "id": client.get(f"/filings/{filing_id}/chunks").json()[0]["id"],
            "kind": "text",
            "text": "Net sales rose.",
            "page": 1,
            "bbox": [1, 2, 3, 4],
            "tokens": 4,
        }
    ]


def test_an_unreadable_filing_fails_the_job_with_the_reason(settings):
    client = client_for(settings, FakeParser(error="The PDF is encrypted."))

    job_id = upload(client).json()["job_id"]

    job = client.get(f"/jobs/{job_id}").json()
    assert (job["status"], job["error"]) == ("failed", "The PDF is encrypted.")


def test_a_filing_with_no_readable_content_fails(settings):
    parser = FakeParser()
    parser.blocks = []
    client = client_for(settings, parser)

    job_id = upload(client).json()["job_id"]

    assert client.get(f"/jobs/{job_id}").json()["status"] == "failed"


def test_a_file_that_is_not_a_pdf_is_rejected(settings):
    response = upload(client_for(settings), b"just text")

    assert response.status_code == 415


def test_an_oversized_filing_is_rejected(settings):
    client = client_for(settings.model_copy(update={"max_upload_mb": 1}))

    response = upload(client, PDF_BYTES + b"0" * 1_100_000)

    assert response.status_code == 413
    assert client.get("/filings").json() == []


def test_the_same_filing_cannot_be_uploaded_twice(settings):
    client = client_for(settings)
    upload(client)

    response = upload(client, name="renamed.pdf")

    assert response.status_code == 409


def test_a_failed_filing_can_be_uploaded_again(settings):
    parser = FakeParser(error="Boom")
    client = client_for(settings, parser)
    first = upload(client).json()
    parser.error = None

    second = upload(client)

    assert second.status_code == 202
    assert second.json()["filing_id"] == first["filing_id"]
    assert client.get(f"/jobs/{second.json()['job_id']}").json()["status"] == "done"
    assert len(client.get(f"/filings/{first['filing_id']}/chunks").json()) == 1


def test_another_user_cannot_see_the_filing_its_chunks_or_its_job(settings):
    client = client_for(settings)
    mine = upload(client).json()
    with make_session_factory(settings).begin() as session:
        other = User(id=uuid.uuid4())
        session.add(other)
    app = cast(FastAPI, client.app)
    app.dependency_overrides[current_user] = lambda: other.id

    assert client.get("/filings").json() == []
    assert client.get(f"/filings/{mine['filing_id']}/chunks").status_code == 404
    assert client.get(f"/jobs/{mine['job_id']}").status_code == 404
    assert upload(client).status_code == 202


def test_jobs_interrupted_by_a_restart_are_marked_failed(settings):
    sessions = make_session_factory(settings)
    with sessions.begin() as session:
        filing = Filing(name="a.pdf", sha256="a" * 64, path="a.pdf")
        job = IngestionJob(filing=filing, status="running")
        session.add(job)

    with client_for(settings) as client:
        body = client.get(f"/jobs/{job.id}").json()

    assert body["status"] == "failed"
    assert "interrupted" in body["error"].lower()


def test_the_uploaded_pdf_can_be_opened_only_by_its_owner(settings):
    client = client_for(settings)
    filing_id = upload(client).json()["filing_id"]

    response = client.get(f"/filings/{filing_id}/file")

    assert response.content == PDF_BYTES
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    with make_session_factory(settings).begin() as session:
        other = User(id=uuid.uuid4())
        session.add(other)
    cast(FastAPI, client.app).dependency_overrides[current_user] = lambda: other.id
    assert client.get(f"/filings/{filing_id}/file").status_code == 404


def test_each_chunk_says_its_type_and_roughly_how_many_tokens_it_holds(settings):
    parser = FakeParser([TextBlock("Net sales rose sharply.", page=2, bbox=(1, 2, 3, 4))])
    client = client_for(settings, parser)
    filing_id = upload(client).json()["filing_id"]

    [chunk] = client.get(f"/filings/{filing_id}/chunks").json()

    assert (chunk["kind"], chunk["page"], chunk["tokens"]) == ("text", 2, 6)  # 23 characters
