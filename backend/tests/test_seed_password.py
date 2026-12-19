"""P04-F03: a missing seed password stops the seed instead of printing a secret."""

import pytest


def test_seed_password_requires_an_environment_value(monkeypatch):
    from app import db

    monkeypatch.delenv("SEED_ADMIN_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="SEED_ADMIN_PASSWORD"):
        db._seed_password("SEED_ADMIN_PASSWORD", "the admin")
