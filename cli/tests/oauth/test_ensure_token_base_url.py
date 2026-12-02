"""A cached token is reused only for the base URL the profile resolves to now (s17-02)."""

import time

from i2g_admin import auth, config


def _fake_login(calls):
    def login(base_url, profile=None):
        calls.append(base_url)
        config.save_credentials(
            {"base_url": base_url, "access_token": "NEW", "expires_at": time.time() + 3600}, profile=profile
        )

    return login


def test_switching_base_url_logs_in_to_the_new_host(monkeypatch):
    config.save_credentials(
        {"base_url": "https://a.example.org", "access_token": "OLD", "expires_at": time.time() + 3600}
    )
    config.set_base_url("https://b.example.org")
    calls = []
    monkeypatch.setattr(auth, "login", _fake_login(calls))
    assert auth.ensure_token() == ("https://b.example.org", "NEW")
    assert calls == ["https://b.example.org"]


def test_trailing_slash_is_the_same_host(monkeypatch):
    config.save_credentials(
        {"base_url": "https://a.example.org/", "access_token": "OLD", "expires_at": time.time() + 3600}
    )
    config.set_base_url("https://a.example.org")
    calls = []
    monkeypatch.setattr(auth, "login", _fake_login(calls))
    assert auth.ensure_token() == ("https://a.example.org/", "OLD")
    assert calls == []


def test_named_profile_compares_its_own_base_url(monkeypatch):
    config.save_credentials(
        {"base_url": "https://a.example.org", "access_token": "OLD", "expires_at": time.time() + 3600}, profile="stage"
    )
    config.set_base_url("https://b.example.org", profile="stage")
    calls = []
    monkeypatch.setattr(auth, "login", _fake_login(calls))
    assert auth.ensure_token(profile="stage") == ("https://b.example.org", "NEW")
    assert calls == ["https://b.example.org"]
