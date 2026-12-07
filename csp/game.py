"""Finds cod.exe. Nothing here opens, reads or attaches to the game process."""

from __future__ import annotations

import os
import re
import winreg

EXE = "cod.exe"
STEAM_APP_ID = "1938090"  # Call of Duty HQ
_VDF = re.compile(r'^\s*"([^"]+)"\s+"([^"]*)"')


def _vdf_values(path: str, key: str) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return [m.group(2).replace("\\\\", "\\") for line in f
                    if (m := _VDF.match(line)) and m.group(1).lower() == key]
    except OSError:
        return []


def find_steam() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = winreg.QueryValueEx(k, "SteamPath")[0]
    except OSError:
        return None
    libs = [os.path.normpath(steam)]
    libs += _vdf_values(os.path.join(steam, "steamapps", "libraryfolders.vdf"), "path")
    for lib in libs:
        dirs = _vdf_values(os.path.join(lib, "steamapps", f"appmanifest_{STEAM_APP_ID}.acf"), "installdir")
        if dirs:
            p = os.path.join(lib, "steamapps", "common", dirs[0], EXE)
            if os.path.isfile(p):
                return p
    return None


def folder_hint(game_path: str) -> str:
    """The last two folders of the game path, as they appear in the connection log."""
    if not game_path:
        return ""
    parts = os.path.normpath(os.path.dirname(game_path)).split(os.sep)
    return ("\\" + "\\".join(parts[-2:]) + "\\").lower() if len(parts) >= 2 else ""
