"""Records the servers that the game contacts, including the connections that are BLOCKED.

It uses the Windows connection log (Security events 5156 = allowed, 5157 = blocked) of the
audit subcategory "Filtering Platform Connection". It never touches the game process.

Differences from the original recorder:
- Blocked connections (5157) are recorded too, so you see which locations the game TRIES.
- All new events are read on each poll (no fixed batch size), so bursts are not lost.
- Any program in the game folder counts, not only cod.exe.
- The recording is saved to disk every few seconds, so a crash does not lose it.
- The audit policy backup is kept on disk and restored at the next start after a crash.
"""

from __future__ import annotations

import csv
import ipaddress
import json
import os
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime

SUBCATEGORY = "{0CCE9226-69AE-11D9-BED3-505054503030}"
NO_WINDOW = 0x08000000
NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
PROTO = {"6": "tcp", "17": "udp", "1": "icmp"}


def _run(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          creationflags=NO_WINDOW, errors="replace")


def restore_stale(data_dir: str) -> bool:
    """Restores the audit policy if an old recording did not stop correctly."""
    backup = os.path.join(data_dir, "auditpol-backup.csv")
    if not os.path.exists(backup):
        return False
    _run(["auditpol", "/restore", f"/file:{backup}"])
    os.remove(backup)
    return True


def disable_audit() -> None:
    """Turns the connection log off (the Windows default)."""
    _run(["auditpol", "/set", f"/subcategory:{SUBCATEGORY}", "/success:disable", "/failure:disable"])


def _public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_multicast or a.is_link_local
                or a.is_unspecified or a.is_reserved or str(a) == "255.255.255.255")


def parse_events(xml_text: str) -> list[dict]:
    """Parses the output of wevtutil /f:xml /e:Events."""
    if not xml_text.strip():
        return []
    root = ET.fromstring(xml_text)
    out = []
    for ev in root.iter(f"{NS}Event"):
        sysn = ev.find(f"{NS}System")
        rec = int(sysn.findtext(f"{NS}EventRecordID", "0"))
        eid = sysn.findtext(f"{NS}EventID", "")
        data = {d.get("Name"): (d.text or "") for d in ev.iter(f"{NS}Data")}
        out.append({"record": rec, "id": eid, **data})
    return out


class Recorder:
    def __init__(self, data_dir: str, exe_names: set[str], folder_hint: str, lookup, on_change=None):
        self.data_dir = data_dir
        self.exe_names = {e.lower() for e in exe_names}
        self.folder_hint = folder_hint.lower()
        self.lookup = lookup
        self.on_change = on_change
        self.servers: dict[tuple[str, str], dict] = {}
        self._lock = threading.Lock()
        self.error = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last = 0
        self.started = None
        self.path = ""

    # ---- audit policy ----
    def _enable_audit(self) -> None:
        os.makedirs(self.data_dir, exist_ok=True)
        backup = os.path.join(self.data_dir, "auditpol-backup.csv")
        if not os.path.exists(backup):
            r = _run(["auditpol", "/backup", f"/file:{backup}"])
            if r.returncode != 0:
                raise RuntimeError("auditpol backup failed: " + (r.stdout + r.stderr).strip())
        r = _run(["auditpol", "/set", f"/subcategory:{SUBCATEGORY}", "/success:enable", "/failure:enable"])
        if r.returncode != 0:
            raise RuntimeError("auditpol set failed (run the app as administrator): " + (r.stdout + r.stderr).strip())

    def _restore_audit(self) -> None:
        restore_stale(self.data_dir)

    # ---- event log ----
    def _latest_record(self) -> int:
        r = _run(["wevtutil", "qe", "Security", "/c:1", "/rd:true", "/f:xml", "/e:Events"])
        if r.returncode != 0:
            raise RuntimeError("Cannot read the Security log: " + r.stderr.strip())
        evs = parse_events(r.stdout)
        return evs[0]["record"] if evs else 0

    def _poll(self) -> None:
        while True:
            q = f"*[System[(EventID=5156 or EventID=5157) and EventRecordID>{self._last}]]"
            r = _run(["wevtutil", "qe", "Security", f"/q:{q}", "/c:5000", "/f:xml", "/e:Events"])
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip() or "wevtutil failed")
            evs = parse_events(r.stdout)
            with self._lock:
                for e in evs:
                    self._last = max(self._last, e["record"])
                    self._add(e)
            if len(evs) < 5000:
                return

    def _matches(self, app: str) -> bool:
        app = app.lower()
        if os.path.basename(app) in self.exe_names:
            return True
        return bool(self.folder_hint) and self.folder_hint in app

    def _add(self, e: dict) -> None:
        if not self._matches(e.get("Application", "")):
            return
        # Source is the local side, Destination the remote side; check both to be safe.
        ip = next((x for x in (e.get("DestAddress", ""), e.get("SourceAddress", "")) if _public(x)), None)
        if not ip:
            return
        proto = PROTO.get(e.get("Protocol", ""), e.get("Protocol", "?"))
        key = (ip, proto)
        now = datetime.now().strftime("%H:%M:%S")
        s = self.servers.get(key)
        if s is None:
            s = self.servers[key] = {
                "ip": ip, "proto": proto, "ports": [], "allowed": 0, "blocked": 0,
                "location": self.lookup.find(ip) if self.lookup else "",
                "program": os.path.basename(e.get("Application", "")), "first": now, "last": now,
            }
        port = e.get("DestPort", "")
        if port and port not in s["ports"] and len(s["ports"]) < 20:
            s["ports"].append(port)
        s["blocked" if e["id"] == "5157" else "allowed"] += 1
        s["last"] = now

    # ---- control ----
    def start(self) -> None:
        self._enable_audit()
        self._last = self._latest_record()
        with self._lock:
            self.servers.clear()
        self.started = datetime.now()
        os.makedirs(os.path.join(self.data_dir, "recordings"), exist_ok=True)
        self.path = os.path.join(self.data_dir, "recordings",
                                 self.started.strftime("recording-%Y%m%d-%H%M%S"))
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        last_save = 0.0
        while not self._stop.is_set():
            try:
                self._poll()
                self.error = ""
            except Exception as ex:  # keep recording; show the problem in the window
                self.error = str(ex)[:300]
            if self.on_change:
                self.on_change()
            if time.time() - last_save > 5:
                self.save()
                last_save = time.time()
            self._stop.wait(2.0)

    def stop(self) -> str:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        try:
            self._poll()  # read the last events
        except Exception:
            pass
        self._restore_audit()
        self.save()
        return self.path

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def rows(self) -> list[dict]:
        with self._lock:
            items = [dict(v, ports=list(v["ports"])) for v in self.servers.values()]
        return sorted(items, key=lambda s: (s["location"] == "", s["location"], s["ip"]))

    def save(self) -> None:
        if not self.path:
            return
        rows = self.rows()
        with open(self.path + ".json", "w", encoding="utf-8") as f:
            json.dump({"started": self.started.isoformat() if self.started else None,
                       "saved": datetime.now().isoformat(), "servers": rows}, f, indent=1)
        with open(self.path + ".csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ip", "proto", "ports", "allowed", "blocked", "location", "program", "first", "last"])
            for s in rows:
                w.writerow([s["ip"], s["proto"], " ".join(s["ports"]), s["allowed"], s["blocked"],
                            s["location"] or "unknown", s["program"], s["first"], s["last"]])
