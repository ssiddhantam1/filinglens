"""The demo account in the running app: made once per full render, with the sample Filings."""

import json
import secrets
import time

import httpx

from pipeline.config import APP, BUILD, REPO

ACCOUNT = BUILD / "account.json"
SHOWN_AS = "analyst@filinglens.test"  # the address on screen, whatever the account is called


def check_running() -> None:
    try:
        httpx.get(f"{APP}/api/health", timeout=5).raise_for_status()
    except httpx.HTTPError as error:
        raise SystemExit(
            f"FilingLens is not answering at {APP}. Start it with `make up`."
        ) from error


def new_account() -> dict[str, str]:
    """A fresh, empty account, so nothing of anyone's is ever shown or deleted."""
    account = {
        "email": f"demo-{int(time.time())}@filinglens.test",
        "password": secrets.token_urlsafe(18),
    }
    with httpx.Client(base_url=APP, timeout=30) as client:
        reply = client.post("/api/auth/register", json=account)
        if reply.status_code != 201:
            raise SystemExit(f"Could not make the demo account: {reply.text}")
    BUILD.mkdir(exist_ok=True)
    ACCOUNT.write_text(json.dumps(account))
    ACCOUNT.chmod(0o600)
    return account


def saved_account() -> dict[str, str]:
    if not ACCOUNT.is_file():
        raise SystemExit("There is no demo account yet. Run a full render first.")
    return json.loads(ACCOUNT.read_text())


def load_filings(account: dict[str, str], names: list[str], minutes: float = 30) -> None:
    """Uploads the sample Filings the video does not upload on camera, and waits for them."""
    with httpx.Client(base_url=APP, timeout=120) as client:
        client.post("/api/auth/login", json=account).raise_for_status()
        held = {f["name"] for f in client.get("/api/filings").raise_for_status().json()}
        for path in (REPO / "sample" / name for name in names if name not in held):
            files = {"file": (path.name, path.read_bytes(), "application/pdf")}
            client.post("/api/filings", files=files).raise_for_status()
        deadline = time.time() + minutes * 60
        while True:
            filings = client.get("/api/filings").raise_for_status().json()
            if failed := [f["name"] for f in filings if f["status"] == "failed"]:
                raise SystemExit(f"These Filings could not be read: {', '.join(failed)}")
            if all(f["status"] == "done" for f in filings):
                return
            if time.time() > deadline:
                raise SystemExit(
                    "The sample Filings are still being read. Try again with --resume."
                )
            ready = sum(f["status"] == "done" for f in filings)
            print(f"  reading Filings: {ready} of {len(filings)}")
            time.sleep(10)
