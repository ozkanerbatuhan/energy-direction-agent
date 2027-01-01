import asyncio
from types import SimpleNamespace

import pytest

from app import auth as fetcher_auth
from app import fetcher


def post(monkeypatch, responses):
    """Run _post_sync against fake responses; return (result, waits, calls)."""
    waits = []
    calls = []

    def request(**kwargs):
        calls.append(kwargs)
        return responses[len(calls) - 1]

    pool = SimpleNamespace(request=request)
    monkeypatch.setattr(fetcher, "_http", pool)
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


def test_fetch_all_data_runs_requests_together_but_limited(monkeypatch):
    started = []
    active = 0
    max_active = 0
    reached_limit = asyncio.Event()
    release = asyncio.Event()

    async def fake_tgt():
        return "ticket"

    async def fake_post(url, body, tgt):
        nonlocal active, max_active
        started.append(url)
        active += 1
        max_active = max(max_active, active)
        if active == fetcher.MAX_CONCURRENT_REQUESTS:
            reached_limit.set()
        await release.wait()
        active -= 1
        if url.endswith(fetcher.EPIAS_SMF_PATH):
            raise RuntimeError("boom")
        return {"url": url}

    monkeypatch.setattr(fetcher, "get_current_tgt", fake_tgt)
    monkeypatch.setattr(fetcher, "_post", fake_post)

    async def run():
        task = asyncio.create_task(fetcher.fetch_all_data("2026-12-20"))
        await reached_limit.wait()
        # The rest are still waiting on the semaphore.
        assert len(started) == fetcher.MAX_CONCURRENT_REQUESTS
        release.set()
        return await task

    result = asyncio.run(run())
    assert max_active == fetcher.MAX_CONCURRENT_REQUESTS
    assert len(started) == 11
    # The failed request is None, the others still came back.
    assert result["finance"]["smf"] is None
    assert result["load_estimation"]["url"].endswith(fetcher.EPIAS_LOAD_ESTIMATION_PATH)
    assert result["outages"]["planned"]["url"].endswith(fetcher.EPIAS_PLANNED_OUTAGE_PATH)


def test_rejected_ticket_is_reported_and_not_retried(monkeypatch, caplog):
    with caplog.at_level("DEBUG"):
        result, waits, calls = post(monkeypatch, [response(401, "TGT-secret has expired")])
    assert result is fetcher.TGT_REJECTED
    assert waits == []
    assert len(calls) == 1
    assert "TGT-" not in caplog.text


def fake_epias(monkeypatch, *, logins):
    """EPİAŞ refuses TGT-old and accepts any other ticket; logins are scripted.

    Returns a dict that counts the requests per ticket and the logins.
    """
    seen = {"TGT-old": 0, "TGT-new": 0, "logins": 0}

    def request(**kwargs):
        ticket = kwargs["headers"]["TGT"]
        seen[ticket] += 1
        if ticket == "TGT-old":
            return response(401, "expired")
        return response(200, '{"ok": true}')

    def request_tgt(username, password):
        seen["logins"] += 1
        result = logins[seen["logins"] - 1]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(fetcher, "_http", SimpleNamespace(request=request))
    monkeypatch.setattr(fetcher.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(fetcher_auth, "_request_tgt_sync", request_tgt)
    monkeypatch.setattr(fetcher_auth, "_current_tgt", "TGT-old")
    return seen


def test_rejected_ticket_logs_in_once_and_repeats_the_requests(monkeypatch):
    seen = fake_epias(monkeypatch, logins=["TGT-new"])

    result = asyncio.run(fetcher.fetch_all_data("2026-12-20"))

    assert seen == {"TGT-old": 11, "TGT-new": 11, "logins": 1}
    assert fetcher_auth._current_tgt == "TGT-new"
    assert result["realtime_consumption"] == {"ok": True}
    assert result["finance"]["system_direction"] == {"ok": True}


def test_failed_login_does_not_repeat_the_requests(monkeypatch):
    seen = fake_epias(monkeypatch, logins=[ValueError("Could not get a TGT, HTTP 500")])

    result = asyncio.run(fetcher.fetch_all_data("2026-12-20"))

    assert seen == {"TGT-old": 11, "TGT-new": 0, "logins": 1}
    assert fetcher_auth._current_tgt == "TGT-old"
    assert result["realtime_consumption"] is None
    assert result["finance"]["smf"] is None


def test_only_refused_requests_are_repeated(monkeypatch):
    seen = fake_epias(monkeypatch, logins=["TGT-new"])
    refused = fetcher.EPIAS_SMF_PATH

    def request(**kwargs):
        ticket = kwargs["headers"]["TGT"]
        seen[ticket] += 1
        if ticket == "TGT-old" and kwargs["url"].endswith(refused):
            return response(401, "expired")
        return response(200, '{"ok": true}')

    monkeypatch.setattr(fetcher, "_http", SimpleNamespace(request=request))

    result = asyncio.run(fetcher.fetch_all_data("2026-12-20"))

    assert seen == {"TGT-old": 11, "TGT-new": 1, "logins": 1}
    assert result["finance"]["smf"] == {"ok": True}
