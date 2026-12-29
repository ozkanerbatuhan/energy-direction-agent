import asyncio
import logging
from types import SimpleNamespace

import pytest

from app import auth

USERNAME = "someone@example.com"
PASSWORD = "not-a-real-password"
TICKET = "TGT-1234-abcdefghijklmnopqrstuvwxyz-cas"
LOCATION = f"https://example.com/cas/v1/tickets/{TICKET}"


def login(monkeypatch, caplog, status, body="", headers=None):
    """Run one ticket refresh against a fake server and return (ticket, log text)."""
    response = SimpleNamespace(status=status, data=body.encode("utf-8"), headers=headers or {})
    pool = SimpleNamespace(request=lambda **kwargs: response)
    monkeypatch.setattr(auth.urllib3, "PoolManager", lambda **kwargs: pool)
    monkeypatch.setattr(auth, "settings", SimpleNamespace(EPIAS_USERNAME=USERNAME, EPIAS_PASSWORD=PASSWORD))
    monkeypatch.setattr(auth, "_current_tgt", None)
    with caplog.at_level(logging.DEBUG):
        asyncio.run(auth.refresh_tgt())
    return auth._current_tgt, caplog.text


@pytest.mark.parametrize(("status", "body", "headers", "source"), [
    (200, TICKET, None, "body"),
    (201, "", {"Location": LOCATION}, "Location"),
])
def test_received_ticket_is_kept_but_not_logged(monkeypatch, caplog, status, body, headers, source):
    ticket, log = login(monkeypatch, caplog, status, body, headers)
    assert ticket == TICKET
    assert f"Got a TGT ({source})." in log
    assert "TGT-" not in log


@pytest.mark.parametrize(("status", "body", "message"), [
    (201, f'<form action="{LOCATION}">', "No TGT in the response, HTTP 201"),
    (401, f"Login failed for {USERNAME} / {PASSWORD}", "Could not get a TGT, HTTP 401"),
])
def test_failed_login_does_not_log_the_response(monkeypatch, caplog, status, body, message):
    ticket, log = login(monkeypatch, caplog, status, body)
    assert ticket is None
    assert message in log
    assert not any(secret in log for secret in ("TGT-", USERNAME, PASSWORD))

def renew(monkeypatch, current, new_tickets, rejected="TGT-old", callers=1):
    """Call renew_rejected_tgt from several callers at once; return (results, logins)."""
    logins = []

    def request_tgt(username, password):
        logins.append(1)
        result = new_tickets[len(logins) - 1]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(auth, "_request_tgt_sync", request_tgt)
    monkeypatch.setattr(auth, "_current_tgt", current)

    async def run():
        return await asyncio.gather(*(auth.renew_rejected_tgt(rejected) for _ in range(callers)))

    return asyncio.run(run()), len(logins)


def test_callers_refused_at_once_share_one_login(monkeypatch):
    results, logins = renew(monkeypatch, "TGT-old", ["TGT-new"], callers=5)
    assert logins == 1
    assert results == ["TGT-new"] * 5


def test_ticket_already_replaced_is_returned_without_a_login(monkeypatch):
    results, logins = renew(monkeypatch, "TGT-newer", ["TGT-unused"])
    assert logins == 0
    assert results == ["TGT-newer"]


def test_failed_renewal_returns_none(monkeypatch):
    results, logins = renew(monkeypatch, "TGT-old", [ValueError("Could not get a TGT, HTTP 500")])
    assert logins == 1
    assert results == [None]
    assert auth._current_tgt == "TGT-old"
