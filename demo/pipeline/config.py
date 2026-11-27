"""Where things are, and the shape of the picture."""

import os
import tomllib
from pathlib import Path

DEMO = Path(__file__).parents[1]
REPO = DEMO.parent
BUILD = DEMO / "build"
SCENES = BUILD / "scenes"
REPORTS = REPO / "backend" / "evals" / "reports"

APP = os.environ.get("DEMO_APP_URL", "http://localhost:8080")

# The page is laid out at VIEW and captured at PICTURE, so text is large and sharp.
VIEW = (1440, 729)
PICTURE = (2560, 1296)
VIDEO = (2560, 1440)  # the bar under the picture holds the captions
FPS = 30


def script() -> dict:
    return tomllib.loads((DEMO / "script.toml").read_text())


def setting(name: str) -> str:
    """From the environment, or the repository's `.env`."""
    if value := os.environ.get(name):
        return value
    env = REPO / ".env"
    for line in env.read_text().splitlines() if env.is_file() else []:
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip("\"'")
    return ""
