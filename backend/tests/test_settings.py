import re
from pathlib import Path

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).parents[2] / ".env.example"


def test_env_example_lists_every_setting():
    listed = {
        line.lstrip("# ").split("=", 1)[0].lower()
        for line in ENV_EXAMPLE.read_text().splitlines()
        if re.match(r"(# )?[A-Z_]+=", line)
    }

    assert listed == set(Settings.model_fields)
