from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from github import Github
from github.GithubIntegration import GithubIntegration


@dataclass(frozen=True)
class AppAuthSettings:
    app_id: int
    private_key_pem: str


def _load_private_key_pem() -> str:
    """
    Preferred:
      - GITHUB_APP_PRIVATE_KEY_FILE=path/to/key.pem
    Fallback:
      - GITHUB_APP_PRIVATE_KEY (supports \\n escapes)
    """
    key_file = os.getenv("GITHUB_APP_PRIVATE_KEY_FILE", "").strip()
    if key_file:
        pem = Path(key_file).read_text(encoding="utf-8")
        if "BEGIN" not in pem:
            raise RuntimeError("Private key file does not look like PEM")
        return pem

    raw = os.getenv("GITHUB_APP_PRIVATE_KEY", "").strip()
    if not raw:
        raise RuntimeError("Set GITHUB_APP_PRIVATE_KEY_FILE (preferred) or GITHUB_APP_PRIVATE_KEY")
    return raw.replace("\\n", "\n")


def load_app_auth_settings() -> AppAuthSettings:
    app_id_raw = os.getenv("GITHUB_APP_ID", "").strip()
    if not app_id_raw:
        raise RuntimeError("GITHUB_APP_ID is not set")
    return AppAuthSettings(app_id=int(app_id_raw), private_key_pem=_load_private_key_pem())


def make_installation_github(installation_id: int) -> Github:
    """
    Returns PyGithub client authenticated as GitHub App installation.
    """
    s = load_app_auth_settings()
    integ = GithubIntegration(s.app_id, s.private_key_pem)
    token = integ.get_access_token(installation_id).token
    return Github(token)
