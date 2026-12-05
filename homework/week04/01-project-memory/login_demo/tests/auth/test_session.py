from app.session import is_session_valid, refresh_expiry


def test_expire_boundary():
    assert is_session_valid(now=100, expires_at=100) is False


def test_refresh_extends_ttl():
    assert refresh_expiry(now=100) == 100 + 30 * 60
