from __future__ import annotations

import re


def extract_issue_number(text: str | None) -> int | None:
    """
    Best-effort parse for "Issue #123" or "#123" in PR title/body.
    """
    if not text:
        return None
    m = re.search(r"(?:issue\s*)?#(\d+)", text, flags=re.IGNORECASE)
    if not m:
        return None
    return int(m.group(1))
