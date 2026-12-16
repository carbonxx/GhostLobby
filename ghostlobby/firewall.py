"""Windows Firewall rules.

All rules are in the group GROUP. Each rule blocks outbound UDP to the IP ranges of one
location. Rules are made with the Windows Firewall COM interface (HNetCfg), which writes all
locations in about 2 seconds; the New-NetFirewallRule command needs more than 20. The script
goes through standard input, so no script file and no execution policy change is necessary.
"""

from __future__ import annotations

import ipaddress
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
    """Quotes text for PowerShell. Non-English letters go in as codes, so no code page can change them."""
    if s.isascii():
        return "'" + s.replace("'", "''") + "'"
    raw = s.encode("utf-16-le")
    units = [raw[i] + 256 * raw[i + 1] for i in range(0, len(raw), 2)]
    return "(-join [char[]]@(" + ",".join(map(str, units)) + "))"


_POLICY = "$p = New-Object -ComObject HNetCfg.FwPolicy2"
_OURS = f"@($p.Rules | Where-Object {{ $_.Grouping -eq '{GROUP}' }})"


def merge(ranges: list[str]) -> list[str]:
    """The same addresses in as few ranges as possible."""
    nets = [ipaddress.ip_network(r, strict=False) for r in ranges]
    return [str(n) for v in (4, 6) for n in ipaddress.collapse_addresses([x for x in nets if x.version == v])]


def _script(blocks: dict[str, list[str]], program: str | None) -> tuple[str, int]:
    """The PowerShell script that replaces all rules, and the number of rules it makes."""
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "$ok = 0; $bad = @(); $why = ''",
        _POLICY,
        f"foreach ($n in @({_OURS} | ForEach-Object {{ $_.Name }})) {{ $p.Rules.Remove($n) }}",
        f"$old = {_OURS}.Count",
    ]
    prog = f"$r.ApplicationName = {_q(program)}; " if program else ""
    total = 0
    for loc_id, ranges in blocks.items():
        addrs = merge(ranges)
        for i in range(0, len(addrs), CHUNK):
            total += 1
            # PowerShell reads this script line by line and goes on after an error, so count each result.
            # Direction 2 = outbound, Protocol 17 = UDP, Action 0 = block, Profiles = all.
            lines.append(
                "try { $r = New-Object -ComObject HNetCfg.FWRule; "
                f"$r.Name = {_q(f'{PREFIX}{loc_id} #{i // CHUNK + 1}')}; $r.Grouping = {_q(GROUP)}; "
                f"$r.Direction = 2; $r.Protocol = 17; $r.RemoteAddresses = {_q(','.join(addrs[i:i + CHUNK]))}; "
                f"{prog}$r.Profiles = 0x7fffffff; $r.Action = 0; $r.Enabled = $true; $p.Rules.Add($r); $ok++ }} "
                f"catch {{ $bad += {_q(loc_id)}; $why = $_.Exception.Message }}"
            )
    lines.append("'DONE|' + $ok + '|' + $old + '|' + (($bad | Select-Object -Unique) -join ', ') + '|' + $why")
    return "\n".join(lines) + "\n", total


def apply(blocks: dict[str, list[str]], program: str | None) -> None:
    """Replaces all rules of the group. Raises RuntimeError unless every rule was written."""
    script, total = _script(blocks, program)
    r = _ps(script)
    done = next((x for x in r.stdout.splitlines() if x.startswith("DONE|")), None)
    if done is None:
        raise RuntimeError("Windows stopped before all blocks were written. " + r.stderr.strip()[-300:])
    _, ok, old, bad, why = done.split("|", 4)
    if old != "0":
        raise RuntimeError(f"Windows did not remove {old or 'the'} old rules. {r.stderr.strip()[-300:]}".strip())
    if int(ok) != total:
        raise RuntimeError(f"{total - int(ok)} of {total} firewall rules failed ({bad}). {why}".strip())


def current() -> tuple[set[str], str | None]:
    """Returns the blocked location ids and the program of the rules ("" = all programs)."""
    r = _ps(
        f"{_POLICY}\n$r = {_OURS}\n"
        "foreach ($x in $r) { if ($x.Enabled) { 'R|' + $x.Name } }\n"
        "if ($r.Count) { 'P|' + $r[0].ApplicationName }\n",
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


def is_on() -> bool:
    """False when Windows Firewall is off for the network in use: then blocks do nothing."""
    r = _ps(
        f"{_POLICY}\n"
        "$off = @(1, 2, 4 | Where-Object { ($p.CurrentProfileTypes -band $_) -and -not $p.FirewallEnabled($_) })\n"
        "'OFF|' + $off.Count\n",
        timeout=60,
    )
    m = re.search(r"^OFF\|(\d+)", r.stdout, re.M)
    return not m or m.group(1) == "0"
