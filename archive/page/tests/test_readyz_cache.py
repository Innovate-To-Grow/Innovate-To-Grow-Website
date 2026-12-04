"""/readyz is public: a passing check is cached, so a client looping on it cannot spend the Sheets key's quota."""

import app as app_module


def _counting_fetch(calls, outcome=({"values": [["ready"]]}, 200)):
    def fetch(url, **kwargs):
        calls.append(url)
        return outcome

    return fetch


def test_repeated_readiness_checks_make_one_upstream_call(client, monkeypatch):
    monkeypatch.setenv("SHEETS_API_KEY", "test-key")
    calls = []
    monkeypatch.setattr(app_module, "_fetch_values", _counting_fetch(calls))
    statuses = [client.get("/readyz").status_code for _ in range(10)]
    statuses.append(client.get("/readyz?bust=1").status_code)  # a query string does not bypass the cache
    assert statuses == [200] * 11
    assert len(calls) == 1
    assert app_module.READINESS_CACHE_SECONDS == 60


def test_a_failed_check_is_retried(client, monkeypatch):
    monkeypatch.setenv("SHEETS_API_KEY", "test-key")
    calls = []
    monkeypatch.setattr(app_module, "_fetch_values", _counting_fetch(calls, ({"error": "upstream unavailable"}, 502)))
    assert [client.get("/readyz").status_code for _ in range(2)] == [503, 503]
    assert len(calls) == 2
