"""
auth.py: EPİAŞ login with a TGT (Ticket Granting Ticket).

• Gets a TGT with a POST request and keeps it at module level.
• The scheduler refreshes it every 90 minutes.
• An asyncio.Lock guards the access.
• Uses urllib3, like eptr2.
"""

import asyncio
import logging
from urllib.parse import quote

import urllib3

from app.config import EPIAS_AUTH_URL, settings

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Module-level TGT state
# ──────────────────────────────────────────────
_current_tgt: str | None = None
_tgt_lock = asyncio.Lock()


def _request_tgt_sync(username: str, password: str) -> str:
    """
    Get a new TGT from the EPİAŞ CAS server with a synchronous POST request.

    Same method as the eptr2 library:
    - Content-Type: application/x-www-form-urlencoded
    - Accept: text/plain
    - Body: username=...&password=...
    - The TGT comes back as plain text in the response body.
    """
    http = urllib3.PoolManager(cert_reqs="CERT_REQUIRED")

    body_str = f"username={quote(username)}&password={quote(password)}"

    res = http.request(
        method="POST",
        url=EPIAS_AUTH_URL,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/plain",
        },
        body=body_str,
        timeout=15.0,
    )

    # refresh_tgt logs these errors, so they must not quote the response:
    # it can contain the user name or the ticket.
    if res.status not in (200, 201):
        raise ValueError(f"Could not get a TGT, HTTP {res.status}")

    res_data = res.data.decode("utf-8").strip()

    if res_data.startswith("TGT-"):
        logger.info("Got a TGT (body).")
        return res_data

    # Sometimes it comes back in the Location header
    location = res.headers.get("Location", "")
    if location:
        tgt = location.rsplit("/", 1)[-1]
        if tgt.startswith("TGT-"):
            logger.info("Got a TGT (Location).")
            return tgt

    raise ValueError(f"No TGT in the response, HTTP {res.status}")


async def refresh_tgt() -> None:
    """
    Refresh the TGT. The scheduler calls this periodically.
    On an error the current TGT is kept.
    """
    global _current_tgt

    try:
        # Run the synchronous HTTP call without blocking the event loop
        loop = asyncio.get_event_loop()
        new_tgt = await loop.run_in_executor(
            None,
            _request_tgt_sync,
            settings.EPIAS_USERNAME,
            settings.EPIAS_PASSWORD,
        )
        async with _tgt_lock:
            _current_tgt = new_tgt
        logger.info("TGT refreshed.")
    except Exception:
        logger.exception("Could not refresh the TGT, keeping the current one.")


async def get_current_tgt() -> str | None:
    """Return the current TGT, or None if there is none yet."""
    async with _tgt_lock:
        return _current_tgt


# Held while a rejected TGT is replaced, so that requests which are refused
# at the same time cause one login, not one each.
_renew_lock = asyncio.Lock()


async def renew_rejected_tgt(rejected: str) -> str | None:
    """
    Replace a TGT that EPİAŞ refused, and return the new one.

    If another caller already replaced it, its TGT is returned without a new
    login. Returns None if the login failed, so the caller does not repeat
    its requests with the ticket that was just refused.
    """
    async with _renew_lock:
        current = await get_current_tgt()
        if current is not None and current != rejected:
            return current
        await refresh_tgt()
        current = await get_current_tgt()
        if current is None or current == rejected:
            return None
        return current
