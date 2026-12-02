"""A request that gets no HTTP answer is reported in one line, and the bearer token is never printed (s17-01)."""

import os
import time

import pytest
import requests
from i2g_admin import config
from i2g_admin.app import app
from i2g_admin.core.network import network_error
from typer.testing import CliRunner

TOKEN = "SECRETTOKEN0123456789abcdefghijklmnopqrstuvwxyz"
runner = CliRunner()


@pytest.fixture
def cached_token():
    base_url = os.environ["I2G_ADMIN_BASE_URL"]  # https://testserver.local, set by the root conftest
    config.save_credentials({"base_url": base_url, "access_token": TOKEN, "expires_at": time.time() + 3600})


def _raising(exc):
    def request(self, method, url, **kwargs):
        exc.request = requests.Request(method, url).prepare()
        raise exc

    return request


def _invoke(monkeypatch, exc, *args):
    monkeypatch.setattr(requests.Session, "request", _raising(exc))
    return runner.invoke(app, [*args, "whoami"])


def test_tracebacks_never_show_locals():
    assert app.pretty_exceptions_show_locals is False


def test_connection_error_is_one_line_without_the_token(monkeypatch, cached_token):
    exc = requests.ConnectionError(f"Connection refused; headers {{'Authorization': 'Bearer {TOKEN}'}}")
    result = _invoke(monkeypatch, exc)
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Could not connect to https://testserver.local (ConnectionError)." in result.output
    assert TOKEN not in result.output


def test_timeout_names_the_timeout_options(monkeypatch, cached_token):
    result = _invoke(monkeypatch, requests.ReadTimeout("Read timed out. (read timeout=30)"), "--debug")
    assert result.exit_code == 1
    assert "The request to https://testserver.local timed out (ReadTimeout)." in result.output
    assert "--read-timeout" in result.output
    assert "Read timed out. (read timeout=30)" in result.output  # --debug adds urllib3's text


def test_other_request_errors_never_print_their_text(monkeypatch, cached_token):
    exc = requests.exceptions.InvalidHeader(f"Invalid return character in header value: 'Bearer {TOKEN}\\n'")
    result = _invoke(monkeypatch, exc, "--debug")
    assert result.exit_code == 1
    assert "The request to https://testserver.local failed (InvalidHeader)." in result.output
    assert TOKEN not in result.output


def test_origin_drops_user_info_and_falls_back_to_the_server():
    exc = requests.ConnectionError("refused")
    exc.request = requests.Request("GET", "https://user:pw@host.example.org:8443/admin-api/x/?q=1").prepare()
    assert str(network_error(exc)).startswith("Could not connect to https://host.example.org:8443 (")
    assert str(network_error(requests.exceptions.JSONDecodeError("bad", "doc", 0))) == (
        "The request to the server failed (JSONDecodeError)."
    )
