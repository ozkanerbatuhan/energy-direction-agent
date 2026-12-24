from types import SimpleNamespace

import pytest

from app import fetcher


def post(monkeypatch, responses):
    """Run _post_sync against fake responses; return (result, waits, calls)."""
    waits = []
    calls = []

    def request(**kwargs):
        calls.append(kwargs)
        return responses[len(calls) - 1]

    pool = SimpleNamespace(request=request)
    monkeypatch.setattr(fetcher.urllib3, "PoolManager", lambda **kwargs: pool)
    monkeypatch.setattr(fetcher.time, "sleep", waits.append)
    result = fetcher._post_sync("https://example.com/data", {"a": 1}, "ticket")
    return result, waits, calls


def response(status, body="{}", headers=None):
    return SimpleNamespace(status=status, data=body.encode("utf-8"), headers=headers or {})


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
def test_retryable_status_is_retried(monkeypatch, status):
    result, waits, calls = post(monkeypatch, [response(status, "busy"), response(200, '{"ok": true}')])
    assert result == {"ok": True}
    assert waits == [fetcher.RETRY_BACKOFF]
    assert len(calls) == 2


def test_retry_after_header_sets_the_wait(monkeypatch):
    result, waits, _ = post(
        monkeypatch,
        [response(429, "slow down", {"Retry-After": "7"}), response(200)],
    )
    assert result == {}
    assert waits == [7.0]


def test_retry_after_is_capped(monkeypatch):
    _, waits, _ = post(
        monkeypatch,
        [response(429, "slow down", {"Retry-After": "999"}), response(200)],
    )
    assert waits == [fetcher.MAX_RETRY_WAIT]


def test_other_errors_are_not_retried(monkeypatch):
    result, waits, calls = post(monkeypatch, [response(400, "bad request")])
    assert result is None
    assert waits == []
    assert len(calls) == 1


def test_gives_up_after_max_retries(monkeypatch):
    result, waits, calls = post(monkeypatch, [response(429, "slow down")] * fetcher.MAX_RETRIES)
    assert result is None
    assert waits == [fetcher.RETRY_BACKOFF, fetcher.RETRY_BACKOFF * 2]
    assert len(calls) == fetcher.MAX_RETRIES
