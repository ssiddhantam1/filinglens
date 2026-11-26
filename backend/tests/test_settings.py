from pathlib import Path

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).parents[2] / ".env.example"


def test_env_example_lists_every_setting():
    listed = {
        line.split("=", 1)[0].lower()
        for line in ENV_EXAMPLE.read_text().splitlines()
        if "=" in line and not line.startswith("#")
    }

    assert listed == set(Settings.model_fields)
