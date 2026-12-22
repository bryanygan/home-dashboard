"""The signed-in cookie: proof of the passcode that can't be used to guess it."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from app.config import settings

COOKIE = "smartpanel"


def _key() -> bytes:
    path = os.path.join(settings.DATA_DIR, "session.key")
    try:
        with open(path, "rb") as f:
            key = f.read()
        if key:
            return key
    except OSError:
        pass
    os.makedirs(settings.DATA_DIR, exist_ok=True)
    key = secrets.token_bytes(32)
    with open(path, "wb") as f:
        f.write(key)
    return key


def token() -> str:
    return hmac.new(_key(), settings.DASHBOARD_PASSCODE.encode(), hashlib.sha256).hexdigest()


def valid(cookie: str | None) -> bool:
    if not settings.DASHBOARD_PASSCODE or not cookie:
        return False
    return hmac.compare_digest(cookie.encode(), token().encode())


def same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())
