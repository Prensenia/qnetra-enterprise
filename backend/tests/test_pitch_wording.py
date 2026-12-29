"""Pitch and docs wording stays honest: first hour, 1930, dilution method, crypto, claims."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8", errors="replace")


def test_pitch_and_readme_state_the_first_hour_limits():
    for text in (_read("README.md"), _read("docs", "pitch-deck.html")):
        low = text.lower()
        assert "lock evidence" in low or "locks the evidence" in low
        assert "1930" in low
        assert "section 94 reply" in low
        assert "golden-hour window" not in low or "first hour" in low


def test_pitch_and_readme_credit_1930_and_lead_with_the_court_stage_pack():
    for text in (_read("README.md"), _read("docs", "pitch-deck.html")):
        low = text.lower()
        assert "cfcfrms" in low
        assert "routes a first-hop hold" in low
        assert "court-stage" in low or "court stage" in low
        assert "speed is secondary" in low


def test_pitch_and_readme_state_claim_status_dilution_method_and_crypto_limit():
    for text in (_read("README.md"), _read("docs", "pitch-deck.html")):
        low = text.lower()
        assert "claimed by victim" in low
        assert "proportional_dilution_v1" in low
        assert "fifo" in low
        assert "not yet proven on a real case" in low
