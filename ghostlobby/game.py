"""Finds cod.exe. Nothing here opens, reads or attaches to the game process."""

from __future__ import annotations

import os
import re
import subprocess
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


# ---- other platforms ----
PLATFORMS = ["Steam", "Battle.net", "Xbox app (PC Game Pass)", "Other"]
NO_WINDOW = 0x08000000


def _cod_in(folder: str, depth: int = 2) -> str | None:
    """Looks for cod.exe in folder and up to depth subfolder levels."""
    if not folder or not os.path.isdir(folder):
        return None
    try:
        for root, dirs, files in os.walk(folder):
            if EXE in (f.lower() for f in files):
                return os.path.join(root, EXE)
            if root[len(folder):].count(os.sep) >= depth:
                dirs.clear()
    except OSError:
        pass
    return None


def find_battlenet() -> str | None:
    """Finds cod.exe from the Windows list of installed programs, then common folders."""
    locations = []
    for hive, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                       (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
        try:
            with winreg.OpenKey(hive, base) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                            name = winreg.QueryValueEx(sub, "DisplayName")[0]
                            if "call of duty" in name.lower():
                                locations.append(winreg.QueryValueEx(sub, "InstallLocation")[0])
                    except OSError:
                        continue
        except OSError:
            continue
    for drive in "CDEFGH":
        for d in (r"Program Files (x86)\Call of Duty", r"Program Files\Call of Duty", r"Games\Call of Duty",
                  r"Call of Duty"):
            locations.append(os.path.join(f"{drive}:" + os.sep, d))
    for loc in locations:
        p = _cod_in(loc)
        if p and "steamapps" not in p.lower():
            return p
    return None


def find_xbox() -> str | None:
    """Finds cod.exe of the Xbox app. Its folder is often protected, so rules can fail there."""
    for drive in "CDEFGH":
        base = os.path.join(f"{drive}:" + os.sep, "XboxGames")
        if os.path.isdir(base):
            for name in os.listdir(base):
                if "call of duty" in name.lower():
                    p = _cod_in(os.path.join(base, name), depth=3)
                    if p:
                        return p
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-AppxPackage -Name '*CallofDuty*' | Select-Object -First 1).InstallLocation"],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        return _cod_in(r.stdout.strip(), depth=3)
    except (OSError, subprocess.SubprocessError):
        return None


def find(platform: str) -> str | None:
    if platform == "Steam":
        return find_steam()
    if platform == "Battle.net":
        return find_battlenet()
    if platform.startswith("Xbox"):
        return find_xbox()
    return None
