"""every setting the code reads is listed in .env.example, and secrets are empty there."""

import re
from pathlib import Path

from app.core.config import Settings

EXAMPLE = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
LISTED = set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]+)=", EXAMPLE, re.MULTILINE)) | set(re.findall(r"\b([A-Z][A-Z0-9_]{3,})=\d", EXAMPLE))


def test_every_setting_is_listed():
    assert {name.upper() for name in Settings.model_fields} - LISTED == set()


def test_secrets_are_empty_in_the_example():
    for name in ("JWT_SECRET", "LLM_API_KEY"):
        assert re.search(rf"^{name}=$", EXAMPLE, re.MULTILINE), f"{name} must be present and empty"


def test_registration_switch_is_documented_as_open_for_local_use():
    assert re.search(r"^ALLOW_REGISTRATION=true$", EXAMPLE, re.MULTILINE) and "false when the app is deployed" in EXAMPLE
