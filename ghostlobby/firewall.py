"""Windows Firewall rules.

All rules are in the group GROUP. Each rule blocks outbound UDP to the IP ranges of one
location. Rules are made with the built-in NetSecurity PowerShell module. The script goes
through standard input, so no script file and no execution policy change is necessary.
"""

from __future__ import annotations

import re
import subprocess

GROUP = "GhostLobby"
PREFIX = "GhostLobby "
CHUNK = 1000  # remote addresses in one rule
NO_WINDOW = 0x08000000


def _ps(script: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "-"],
        input=script, capture_output=True, text=True, timeout=timeout,
        creationflags=NO_WINDOW,
    )


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def apply(blocks: dict[str, list[str]], program: str | None) -> None:
    """Removes all rules of the group, then adds rules for each location in blocks."""
    lines = [
        "$ErrorActionPreference = 'Stop'",
        f"Remove-NetFirewallRule -Group {_q(GROUP)} -ErrorAction SilentlyContinue",
    ]
    prog = f" -Program {_q(program)}" if program else ""
    for loc_id, ranges in blocks.items():
        for i in range(0, len(ranges), CHUNK):
            addrs = ",".join(_q(r) for r in ranges[i:i + CHUNK])
            name = f"{PREFIX}{loc_id} #{i // CHUNK + 1}"
            lines.append(
                f"New-NetFirewallRule -DisplayName {_q(name)} -Group {_q(GROUP)} "
                f"-Direction Outbound -Action Block -Protocol UDP -Profile Any "
                f"-RemoteAddress @({addrs}){prog} | Out-Null"
            )
    r = _ps("\n".join(lines))
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-800:] or "PowerShell failed")


def clear() -> None:
    apply({}, None)


def current() -> tuple[set[str], str | None]:
    """Returns the blocked location ids and the program of the rules ("" = all programs)."""
    r = _ps(
        f"$r = Get-NetFirewallRule -Group {_q(GROUP)} -ErrorAction SilentlyContinue\n"
        "foreach ($x in $r) { 'R|' + $x.DisplayName }\n"
        "if ($r) { 'P|' + ($r | Select-Object -First 1 | Get-NetFirewallApplicationFilter).Program }",
        timeout=120,
    )
    locs, program = set(), None
    for line in r.stdout.splitlines():
        if line.startswith("R|"):
            m = re.match(rf"^{re.escape(PREFIX)}(.+) #\d+$", line[2:].strip())
            if m:
                locs.add(m.group(1))
        elif line.startswith("P|"):
            p = line[2:].strip()
            program = "" if p.lower() in ("any", "") else p
    return locs, program
