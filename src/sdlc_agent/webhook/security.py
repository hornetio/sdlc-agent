from __future__ import annotations

import hashlib
import hmac
import os


def verify_github_signature(body: bytes, signature_256: str | None) -> bool:
    secret = os.getenv("GITHUB_WEBHOOK_SECRET", "").encode("utf-8")
    if not secret:
        # If secret isn't set, we consider it insecure; reject.
        return False

    if not signature_256 or not signature_256.startswith("sha256="):
        return False

    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    provided = signature_256.removeprefix("sha256=")
    return hmac.compare_digest(expected, provided)
