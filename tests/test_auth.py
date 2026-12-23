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