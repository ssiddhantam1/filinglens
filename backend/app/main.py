from fastapi import FastAPI

from app.api import health
from app.core.config import Settings
from app.db.session import make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="FilingLens")
    app.state.settings = settings
    app.state.sessions = make_session_factory(settings)
    app.include_router(health.router)
    return app
