"""Checks GitHub for a newer release. It only reads the version number; it downloads nothing."""

from __future__ import annotations

import json
import re
import urllib.request

from . import REPO, __version__

RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
REPO_URL = f"https://github.com/{REPO}"
_API = f"https://api.github.com/repos/{REPO}/releases/latest"


def _parse(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def newer_version() -> str | None:
    """Returns the latest release tag if it is newer than this app, else None."""
    req = urllib.request.Request(_API, headers={"User-Agent": "GhostLobby",
                                                "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        tag = json.load(resp).get("tag_name", "")
    return tag if tag and _parse(tag) > _parse(__version__) else None
