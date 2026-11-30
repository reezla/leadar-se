from lead_finder.config import settings_from_secrets
from lead_finder.ui.access_gate import password_matches


def test_password_matches_exact_value() -> None:
    assert password_matches("s3cret", "s3cret")


def test_password_rejects_wrong_or_missing_value() -> None:
    assert not password_matches("nope", "s3cret")
    assert not password_matches(None, "s3cret")
    assert not password_matches("", "s3cret")


def test_empty_expected_password_never_matches() -> None:
    assert not password_matches("", "")
    assert not password_matches("anything", None)


def test_app_password_reads_from_secrets() -> None:
    assert settings_from_secrets({"APP_PASSWORD": "pw"}) == {"app_password": "pw"}
