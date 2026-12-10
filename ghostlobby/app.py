"""GhostLobby window (tkinter)."""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, ttk

from . import __version__, firewall, game, recorder, regions, theme, update, zones

APP = "GhostLobby"
DATA = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP)
NO_WINDOW = 0x08000000


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _night_distance(loc_id: str) -> float:
    """Hours between the location's local time and 04:00, the emptiest time of night."""
    t = zones.local_time(loc_id)
    if t is None:
        return 99.0
    d = abs(t.hour + t.minute / 60 - 4)
    return min(d, 24 - d)


def quiet_ranges(loc_id: str, day_start: datetime) -> list[tuple[int, int]]:
    """Quiet periods of a location during the user's day, as (start, end) in half hours 0-48."""
    slots = [bool(zones.is_quiet(loc_id, (day_start + timedelta(minutes=30 * i)).astimezone(timezone.utc)))
             for i in range(48)]
    out, i = [], 0
    while i < 48:
        if slots[i]:
            j = i
            while j < 48 and slots[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _unknown_label(row: dict) -> str:
    """Explains common connections that are not Call of Duty game servers."""
    ports = [int(p) for p in row.get("ports", []) if str(p).isdigit()]
    if row.get("proto") == "udp" and ports and all(27000 <= p <= 27200 for p in ports):
        return "Steam relay (not a game server)"
    if row.get("proto") == "tcp" and ports and all(p in (80, 443) for p in ports):
        return "web (not a game server)"
    return "unknown"


def windows_24h() -> bool:
    """True when Windows shows times in 24-hour format."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as k:
            return "H" in winreg.QueryValueEx(k, "sShortTime")[0]
    except OSError:
        return True


TIME_FORMATS = {"windows": "Same as Windows", "24": "24-hour (18:30)", "12": "12-hour (6:30 PM)"}


def fmt_time(t: datetime, h24: bool) -> str:
    if h24:
        return t.strftime("%H:%M")
    return t.strftime("%I:%M %p").lstrip("0")


def fmt_hour(h: int, h24: bool) -> str:
    """Short label for a whole hour on the timeline scale."""
    if h24:
        return f"{h:02d}"
    h %= 24
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}"


def _hhmm(slot: int, h24: bool = True) -> str:
    slot %= 48
    t = datetime(2000, 1, 1, slot // 2, 30 * (slot % 2))
    return fmt_time(t, h24)


class Settings:
    def __init__(self):
        self.path = os.path.join(DATA, "settings.json")
        self.game_path = ""
        self.all_programs = False
        self.help_at_start = True
        self.time_format = "windows"
        self.platform = "Steam"
        self.auto_update_list = True
        self.check_app_updates = True
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.game_path = d.get("game_path", "")
            self.all_programs = bool(d.get("all_programs", False))
            self.help_at_start = bool(d.get("help_at_start", True))
            self.time_format = d.get("time_format", "windows") if d.get("time_format") in TIME_FORMATS else "windows"
            self.platform = d.get("platform", "Steam") if d.get("platform") in game.PLATFORMS else "Steam"
            self.auto_update_list = bool(d.get("auto_update_list", True))
            self.check_app_updates = bool(d.get("check_app_updates", True))
        except (OSError, ValueError):
            pass

    def save(self):
        os.makedirs(DATA, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"game_path": self.game_path, "all_programs": self.all_programs,
                       "help_at_start": self.help_at_start, "time_format": self.time_format, "platform": self.platform,
                       "auto_update_list": self.auto_update_list,
                       "check_app_updates": self.check_app_updates}, f, indent=2)


class App:
    def __init__(self, root: tk.Tk, admin: bool):
        self.root = root
        self.admin = admin
        self.settings = Settings()
        self.rl: regions.RegionList | None = None
        self.lookup: regions.Lookup | None = None
        self.applied: set[str] = set()
        self.pending: set[str] = set()
        self.pings: dict[str, str] = {}
        self.rec: recorder.Recorder | None = None
        self.busy = False
        self.theme = getattr(root, "_gl_theme", None) or theme.Theme(root)
        root._gl_theme = self.theme
        self.pal = self.theme.p

        root.title(f"{APP} - empty DMZ lobby finder")
        root.geometry("960x680")
        root.minsize(800, 500)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._build()

        if self.admin and recorder.restore_stale(DATA):
            self.status("Restored the audit policy from an old recording.")
        if not self.settings.game_path:
            p = game.find(self.settings.platform)
            if p:
                self.settings.game_path = p
                self.settings.save()
        self.path_var.set(self.settings.game_path)

        self.rl = regions.load(DATA)
        if self.rl:
            self._data_ready()
        self.background(self._startup, "Loading...")
        self._tick()
        if self.settings.help_at_start:
            self.root.after(800, lambda: self.show_help("Welcome to GhostLobby", at_start=True))

    # ---------- layout ----------
    def _build(self):
        top = ttk.Frame(self.root, padding=(10, 8, 10, 0))
        top.pack(fill="x")
        ttk.Label(top, text="Game:").pack(side="left")
        self.path_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.path_var, state="readonly").pack(side="left", fill="x", expand=True, padx=6)
        self.platform_var = tk.StringVar(value=self.settings.platform)
        cb = ttk.Combobox(top, textvariable=self.platform_var, values=game.PLATFORMS, state="readonly", width=22)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.set_platform())
        ttk.Button(top, text="Find game", command=self.find_game).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="Select cod.exe", command=self.browse_game).pack(side="left", padx=(6, 0))

        opts = ttk.Frame(self.root, padding=(10, 6, 10, 0))
        opts.pack(fill="x")
        self.all_var = tk.BooleanVar(value=self.settings.all_programs)
        ttk.Checkbutton(opts, text="Block for all programs (use only if blocks do not work)",
                        variable=self.all_var, command=self.toggle_all).pack(side="left")
        ttk.Button(opts, text="Help", command=self.show_help).pack(side="right")
        ttk.Button(opts, text="Settings", command=lambda: SettingsWindow(self)).pack(side="right", padx=6)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=10, pady=8)
        nb.add(self._build_locations(nb), text="Locations")
        nb.add(self._build_recorder(nb), text="Record servers")
        nb.add(self._build_times(nb), text="Quiet times")
        nb.bind("<<NotebookTabChanged>>", lambda e: self.draw_times())

        self.status_var = tk.StringVar(value="" if self.admin else
                                       "Not running as administrator: you can look, but Apply and Record do not work.")
        ttk.Separator(self.root).pack(fill="x")
        bottom = ttk.Frame(self.root, padding=(10, 5, 10, 6))
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=self.status_var).pack(side="left")
        self.info_var = tk.StringVar()
        ttk.Label(bottom, textvariable=self.info_var, style="Muted.TLabel").pack(side="right")

    def _build_locations(self, parent):
        f = ttk.Frame(parent, padding=6)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 6))
        def gap():
            ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8, pady=3)
        ttk.Button(bar, text="Block all", command=self.block_all).pack(side="left")
        ttk.Button(bar, text="Unblock all", command=self.unblock_all).pack(side="left", padx=(4, 0))
        gap()
        ttk.Button(bar, text="Play now", command=self.play_now).pack(side="left")
        ttk.Button(bar, text="Try next", command=self.try_next).pack(side="left", padx=(4, 0))
        ttk.Button(bar, text="Night only", command=self.allow_quiet).pack(side="left", padx=(4, 0))
        gap()
        ttk.Button(bar, text="Test ping", command=self.test_ping).pack(side="left")
        self.apply_btn = ttk.Button(bar, text="Apply", command=self.apply, style="Accent.TButton")
        self.apply_btn.pack(side="right")
        ttk.Button(bar, text="Reset", command=self.reset).pack(side="right", padx=4)

        cols = ("time", "quiet", "ping", "state")
        self.tree = ttk.Treeview(f, columns=cols, selectmode="none")
        self.tree.heading("#0", text="Location   (checked = blocked)", anchor="w")
        for c, t, w in (("time", "Local time", 90), ("quiet", "Quiet now", 90),
                        ("ping", "Ping", 70), ("state", "Status", 150)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center", stretch=False)
        self.tree.column("#0", width=340)
        sb = ttk.Scrollbar(f, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.tag_configure("region", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("blocked", foreground=self.pal["blocked"])
        self.tree.tag_configure("quiet", foreground=self.pal["quiet"])
        self.tree.tag_configure("changed", background=self.pal["changed"])
        return f

    def _build_recorder(self, parent):
        f = ttk.Frame(parent, padding=6)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 6))
        self.rec_btn = ttk.Button(bar, text="Start recording", command=self.toggle_record)
        self.rec_btn.pack(side="left")
        ttk.Button(bar, text="Open recordings folder", command=self.open_recordings).pack(side="left", padx=6)
        self.rec_var = tk.StringVar(value="Start recording first, then start the game and search for a match.")
        ttk.Label(bar, textvariable=self.rec_var).pack(side="left", padx=6)

        cols = ("proto", "ports", "result", "location", "program", "last")
        self.rtree = ttk.Treeview(f, columns=cols, selectmode="browse")
        self.rtree.heading("#0", text="Server IP")
        self.rtree.column("#0", width=150)
        for c, t, w in (("proto", "Proto", 50), ("ports", "Ports", 110), ("result", "Result", 110),
                        ("location", "Location", 220), ("program", "Program", 110), ("last", "Last seen", 80)):
            self.rtree.heading(c, text=t)
            self.rtree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(f, orient="vertical", command=self.rtree.yview)
        self.rtree.configure(yscrollcommand=sb.set)
        self.rtree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.rtree.tag_configure("blocked", foreground=self.pal["blocked"])
        return f

    def _build_times(self, parent):
        f = ttk.Frame(parent, padding=6)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Green = quiet there (02:00-08:00 local), shown in your time.",
                  style="Muted.TLabel").pack(side="left")
        self.times_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Show all locations", variable=self.times_all,
                        command=self.draw_times).pack(side="right")
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.times = tk.Canvas(box, background=self.pal["surface"], highlightthickness=1,
                               highlightbackground=self.pal["line"], bd=0)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.times.yview)
        self.times.configure(yscrollcommand=sb.set)
        self.times.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.times.bind("<Configure>", lambda e: self.draw_times())
        self.times.bind("<MouseWheel>", lambda e: self.times.yview_scroll(-e.delta // 120, "units"))
        return f

    def draw_times(self):
        c = getattr(self, "times", None)
        if c is None or not self.rl:
            return
        p = self.pal
        c.delete("all")
        w = max(c.winfo_width(), 600)
        name_w, range_w, pad, row_h, head_h = 210, 190, 12, 30, 44
        x0, x1 = name_w, w - range_w - pad
        now = datetime.now().astimezone()
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        mine = self._my_locations()
        if self.times_all.get():
            rest = sorted((l.id for l in self.rl.locations() if l.id not in mine), key=_night_distance)
        else:
            rest = []
        font, bold, small = ("Segoe UI", 10), ("Segoe UI", 10, "bold"), ("Segoe UI", 9)
        h24 = self.h24

        # Hour scale.
        c.create_text(pad, 14, text="Your time", anchor="w", fill=p["muted"], font=small)
        for h in range(0, 25, 3):
            x = x0 + (x1 - x0) * h / 24
            if h < 24:  # the end of the day has no label, so it doesn't touch the column heading
                c.create_text(x, 14, text=fmt_hour(h, h24), fill=p["muted"], font=small)
            c.create_line(x, 26, x, 30, fill=p["line"])
        c.create_text(x1 + pad, 14, text="Quiet (your time)", anchor="w", fill=p["muted"], font=small)

        y = head_h
        sections = [("Your locations (from your recordings)", mine)]
        if rest:
            sections.append(("Other locations (your game may not reach these)", rest))
        if not mine:
            c.create_text(pad, y + 10, anchor="w", fill=p["text"], font=font,
                          text="No locations yet: record once on the Record servers tab.")
            y += row_h
        for title, ids in sections:
            if not ids:
                continue
            c.create_text(pad, y + 10, text=title, anchor="w", fill=p["muted"], font=("Segoe UI", 9, "bold"))
            y += 26
            for lid in ids:
                quiet = zones.is_quiet(lid)
                mid = y + row_h / 2
                c.create_text(pad, mid, text=self.rl.location(lid).name, anchor="w",
                              fill=p["quiet"] if quiet else p["text"], font=bold if quiet else font)
                c.create_rectangle(x0, mid - 5, x1, mid + 5, fill=p["heading"], outline=p["line"])
                ranges = quiet_ranges(lid, day)
                for a, b in ranges:
                    c.create_rectangle(x0 + (x1 - x0) * a / 48, mid - 5, x0 + (x1 - x0) * b / 48, mid + 5,
                                       fill=p["quiet"], outline="")
                # Join a period that runs over midnight into one label.
                if len(ranges) >= 2 and ranges[0][0] == 0 and ranges[-1][1] == 48:
                    labels = [(ranges[-1][0], ranges[0][1])] + ranges[1:-1]
                else:
                    labels = ranges
                text = ", ".join(f"{_hhmm(a, h24)}-{_hhmm(b, h24)}" for a, b in labels) or "-"
                c.create_text(x1 + pad, mid, text=text, anchor="w", fill=p["text"], font=font)
                y += row_h
            y += 8
        # Now line.
        xn = x0 + (x1 - x0) * (now.hour * 60 + now.minute) / 1440
        c.create_line(xn, 30, xn, y, fill=p["accent"], width=2)
        c.create_text(xn, 36, text=f"now {fmt_time(now, h24)}", fill=p["accent"], font=("Segoe UI", 8, "bold"), anchor="n")
        c.configure(scrollregion=(0, 0, w, y + 6))

    # ---------- helpers ----------
    @property
    def h24(self) -> bool:
        f = self.settings.time_format
        return windows_24h() if f == "windows" else f == "24"

    def status(self, text: str):
        self.root.after(0, self.status_var.set, text)

    def background(self, fn, msg: str):
        if self.busy:
            messagebox.showinfo(APP, "Please wait: the app is still working on the last task.")
            return
        self.busy = True
        self.status_var.set(msg)

        def run():
            try:
                fn()
            except Exception as ex:
                self.status(f"Error: {ex}")
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True).start()

    def _startup(self):
        if self.rl is None:
            self.rl = regions.update(DATA)
            self.root.after(0, self._data_ready)
        locs, program = firewall.current()
        self.root.after(0, self._rules_loaded, locs, program)
        if self.settings.check_app_updates:
            try:
                tag = update.newer_version()
                if tag:
                    self.root.after(1500, self.status_var.set,
                                    f"GhostLobby {tag} is available. Open Settings > About to download it.")
            except Exception:
                pass  # offline: try again next start
        if self.settings.auto_update_list and self._list_age_days() >= 7:
            try:
                self.rl = regions.update(DATA)
                self.root.after(0, self._data_ready)
            except Exception:
                pass  # keep the current list

    def _list_age_days(self) -> int:
        try:
            t = datetime.strptime(self.rl.generated, "%Y-%m-%dT%H:%M:%SZ")
            return (datetime.utcnow() - t).days
        except (ValueError, AttributeError):
            return 999

    def _rules_loaded(self, locs, program):
        self.applied = set(locs)
        self.pending = set(locs)
        if program == "" and locs:
            self.all_var.set(True)
        self.refresh()
        n = len(self.applied)
        self.status_var.set(f"{n} locations blocked." if n else "No locations blocked.")

    def _data_ready(self):
        self.lookup = regions.Lookup(self.rl)
        self.refresh()

    # ---------- location tree ----------
    def refresh(self):
        if not self.rl:
            return
        open_state = {i: self.tree.item(i, "open") for i in self.tree.get_children()}
        self.tree.delete(*self.tree.get_children())
        h24 = self.h24
        for r in self.rl.regions:
            ids = [l.id for l in r.locations]
            nb = sum(i in self.pending for i in ids)
            box = "on" if nb == len(ids) and ids else "off" if nb == 0 else "part"
            self.tree.insert("", "end", iid="R:" + r.id, text=f"  {r.name}", image=self.theme.boxes[box],
                             values=("", "", "", f"{nb} of {len(ids)} blocked"), tags=("region",),
                             open=open_state.get("R:" + r.id, True))
            for l in r.locations:
                t = zones.local_time(l.id)
                quiet = zones.is_quiet(l.id)
                tags = []
                if l.id in self.applied:
                    tags.append("blocked")
                elif quiet:
                    tags.append("quiet")
                changed = (l.id in self.pending) != (l.id in self.applied)
                if changed:
                    tags.append("changed")
                state = "blocked" if l.id in self.applied else "allowed"
                if changed:
                    state = "will block" if l.id in self.pending else "will allow"
                self.tree.insert("R:" + r.id, "end", iid="L:" + l.id, text=f"  {l.name}",
                                 image=self.theme.boxes["on" if l.id in self.pending else "off"],
                                 values=(fmt_time(t, h24) if t else "", "night" if quiet else "",
                                         self.pings.get(l.id, ""), state), tags=tags)
        n_changed = len(self.pending ^ self.applied)
        self.apply_btn.configure(text=f"Apply ({n_changed})" if n_changed else "Apply")
        self.info_var.set(f"{len(self.applied)} of {len(self.rl.locations())} blocked   |   "
                          f"server list {self.rl.generated[:10]}")

    def on_click(self, event):
        if self.tree.identify_region(event.x, event.y) not in ("tree", "cell"):
            return
        if self.tree.identify_element(event.x, event.y).endswith("indicator"):
            return  # expand / collapse arrow
        iid = self.tree.identify_row(event.y)
        if not iid or not self.rl:
            return
        if iid.startswith("R:"):
            r = next(x for x in self.rl.regions if x.id == iid[2:])
            ids = {l.id for l in r.locations}
            if ids <= self.pending:
                self.pending -= ids
            else:
                self.pending |= ids
        else:
            self.pending ^= {iid[2:]}
        self.refresh()

    def block_all(self):
        if self.rl:
            self.pending = {l.id for l in self.rl.locations()}
            self.refresh()

    def unblock_all(self):
        self.pending = set()
        self.refresh()

    def allow_quiet(self):
        if not self.rl:
            return
        quiet = {l.id for l in self.rl.locations() if zones.is_quiet(l.id)}
        self.pending = {l.id for l in self.rl.locations()} - quiet
        self.refresh()
        names = ", ".join(l.name for l in self.rl.locations() if l.id in quiet) or "none"
        self.status_var.set(f"Allowed (local night now): {names}. Select Apply.")

    def _last_recording(self) -> list[dict]:
        folder = os.path.join(DATA, "recordings")
        try:
            files = sorted(f for f in os.listdir(folder) if f.endswith(".json"))
        except OSError:
            return []
        for name in reversed(files):
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    rows = json.load(f).get("servers", [])
            except (OSError, ValueError):
                continue
            if any(r.get("proto") == "udp" for r in rows):
                return rows
        return []

    def _my_locations(self) -> list[str]:
        """Locations the game really connected to (allowed UDP), from every recording."""
        if not self.rl:
            return []
        by_name = {l.name: l.id for l in self.rl.locations()}
        folder = os.path.join(DATA, "recordings")
        found: set[str] = set()
        try:
            names = [f for f in os.listdir(folder) if f.endswith(".json")]
        except OSError:
            names = []
        for name in names:
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    rows = json.load(f).get("servers", [])
            except (OSError, ValueError):
                continue
            for r in rows:
                if r.get("proto") == "udp" and r.get("allowed") and r.get("location") in by_name:
                    found.add(by_name[r["location"]])
        return sorted(found, key=_night_distance)

    def _need_recording(self):
        messagebox.showinfo(APP, "\n".join([
            "GhostLobby doesn't know your locations yet. Record once:", "",
            "1. Click Unblock all, then Apply.",
            "2. On Record servers, click Start recording.",
            "3. Start the game and search for a DMZ match.",
            "4. Click Stop recording once you're in a match.",
            "5. Come back and click Play now."]))

    def play_now(self):
        """Allows only the one location (of yours) that is closest to 04:00 local time, then applies."""
        mine = self._my_locations()
        if not mine:
            self._need_recording()
            return
        best = mine[0]
        self.pending = {l.id for l in self.rl.locations()} - {best}
        self.refresh()
        self.apply(done=f"Playing on {self._where(best)}. Restart the game and search. "
                        "Data center error? Click Try next.")

    def try_next(self):
        """Also allows the next-quietest location of yours, then applies."""
        mine = self._my_locations()
        if not mine:
            self._need_recording()
            return
        allowed = {l.id for l in self.rl.locations()} - self.pending
        nxt = next((i for i in mine if i not in allowed), None)
        if nxt is None:
            messagebox.showinfo(APP, "All the locations your game has used are allowed already.\n\n"
                                     "Click Unblock all, then Apply, to play normally.")
            return
        self.pending.discard(nxt)
        self.refresh()
        names = ", ".join(self.rl.location(i).name for i in mine if i not in self.pending)
        self.apply(done=f"Added {self._where(nxt)}. Allowed now: {names}. Restart the game.")

    def _where(self, loc_id: str) -> str:
        t = zones.local_time(loc_id)
        night = ", night" if zones.is_quiet(loc_id) else ""
        return f"{self.rl.location(loc_id).name} ({fmt_time(t, self.h24)} there{night})" if t else self.rl.location(loc_id).name

    def reset(self):
        self.pending = set(self.applied)
        self.refresh()

    def apply(self, done: str | None = None):
        if not self.admin:
            messagebox.showwarning(APP, "Start the app as administrator to change firewall rules.")
            return
        if not self.rl:
            return
        program = None if self.all_var.get() else (self.settings.game_path or None)
        if not program and not self.all_var.get():
            messagebox.showwarning(APP, "Select cod.exe first, or turn on 'Block for all programs'.")
            return
        blocks = {l.id: l.ranges for l in self.rl.locations() if l.id in self.pending}
        if self.rl and len(blocks) == len(self.rl.locations()):
            if not messagebox.askyesno(APP, "All locations are blocked. The game will not find a data center.\n\nApply anyway?"):
                return

        def run():
            firewall.apply(blocks, program)
            locs, prog = firewall.current()
            self.root.after(0, self._rules_loaded, locs, prog)
            self.status(done or f"Applied. {len(locs)} locations blocked. Restart the game if it is open.")
        self.background(run, "Applying firewall rules...")

    def toggle_all(self):
        self.settings.all_programs = self.all_var.get()
        self.settings.save()

    def set_platform(self):
        self.settings.platform = self.platform_var.get()
        self.settings.save()
        self.find_game()

    def find_game(self):
        platform = self.settings.platform
        if platform == "Other":
            self.browse_game()
            return
        p = game.find(platform)
        if not p:
            self.status_var.set(f"cod.exe was not found for {platform}. Use 'Select cod.exe'.")
            return
        self.settings.game_path = p
        self.settings.save()
        self.path_var.set(p)
        self.status_var.set(f"Found the game ({platform}).")
        if platform.startswith("Xbox") and not self.all_var.get():
            if messagebox.askyesno(APP, "The Xbox app protects its game folder, so blocks for cod.exe may not "
                                        "work there.\n\nTurn on 'Block for all programs'? (Recommended for Xbox)"):
                self.all_var.set(True)
                self.toggle_all()

    def browse_game(self):
        p = filedialog.askopenfilename(title="Select cod.exe", filetypes=[("cod.exe", "cod.exe"), ("Programs", "*.exe")])
        if p:
            self.settings.game_path = os.path.normpath(p)
            self.settings.save()
            self.path_var.set(self.settings.game_path)

    def test_ping(self):
        if not self.rl:
            return

        def ping(ip: str) -> int | None:
            r = subprocess.run(["ping", "-n", "2", "-w", "1000", ip], capture_output=True, text=True,
                               creationflags=NO_WINDOW, errors="replace")
            ms = re.findall(r"[=<](\d+)\s*ms", r.stdout)
            return min(int(x) for x in ms) if ms else None

        def run():
            locs = self.rl.locations()
            with ThreadPoolExecutor(16) as ex:
                for l in locs:
                    if not l.ping_ips:
                        self.pings[l.id] = "-"
                results = {l.id: list(ex.map(ping, l.ping_ips)) for l in locs if l.ping_ips}
            for lid, vals in results.items():
                vals = [v for v in vals if v is not None]
                self.pings[lid] = f"{min(vals)} ms" if vals else "no reply"
            self.root.after(0, self.refresh)
            self.status("Ping test done. '-' = no test address (Google Cloud servers do not reply to ping).")
        self.background(run, "Testing ping...")

    # ---------- recorder ----------
    def toggle_record(self):
        if self.rec and self.rec.running:
            path = self.rec.stop()
            self.rec_btn.configure(text="Start recording")
            self.rec_var.set(f"Saved: {path}.csv")
            self._show_rows()
            return
        if not self.admin:
            messagebox.showwarning(APP, "Start the app as administrator to record.")
            return
        self.rec = recorder.Recorder(DATA, {game.EXE}, game.folder_hint(self.settings.game_path),
                                     self.lookup, on_change=lambda: self.root.after(0, self._show_rows))
        try:
            self.rec.start()
        except Exception as ex:
            messagebox.showerror(APP, str(ex))
            return
        self.rec_btn.configure(text="Stop recording")
        self.rec_var.set("Recording... search for a match now.")

    def _show_rows(self):
        if not self.rec:
            return
        rows = self.rec.rows()
        self.rtree.delete(*self.rtree.get_children())
        for s in rows:
            if s["blocked"] and not s["allowed"]:
                res, tags = f"BLOCKED x{s['blocked']}", ("blocked",)
            elif s["blocked"]:
                res, tags = f"both {s['allowed']}/{s['blocked']}", ("blocked",)
            else:
                res, tags = f"allowed x{s['allowed']}", ()
            self.rtree.insert("", "end", text=s["ip"], tags=tags,
                              values=(s["proto"], " ".join(s["ports"]), res, s["location"] or _unknown_label(s),
                                      s["program"], s["last"]))
        if self.rec.running:
            msg = f"Recording... {len(rows)} servers."
            if self.rec.error:
                msg += f"  Problem: {self.rec.error}"
            self.rec_var.set(msg)

    STEPS = [
        ("Record once", "On the Record servers tab, click Start recording before you start the game. "
                        "Then start the game, search for DMZ, and click Stop once you're in a match."),
        ("Play now", "On the Locations tab, click Play now. It allows only your quietest location and applies it."),
        ("Play", "Restart the game and search again."),
    ]
    NOTES = [
        "You only record once. Next time, just do steps 2 and 3.",
        "\"Unable to connect to a data center\"? Click Try next to allow one more of your locations.",
        "The Quiet times tab shows when each of your locations is quiet, in your time.",
        "For solo lobbies, turn Squad Fill off in the game before you search.",
        "You can close GhostLobby after Apply. The blocks stay on until you click Unblock all, then Apply.",
    ]

    def show_help(self, title: str = "How to use GhostLobby", at_start: bool = False):
        w = tk.Toplevel(self.root)
        w.title(APP)
        w.resizable(False, False)
        w.transient(self.root)
        self.theme.window(w)
        body = ttk.Frame(w, padding=(20, 16))
        body.pack(fill="both")
        ttk.Label(body, text=title, style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        for n, (head, text) in enumerate(self.STEPS, 1):
            row = ttk.Frame(body)
            row.pack(fill="x", pady=(0, 8))
            ttk.Label(row, text=str(n), style="Badge.TLabel").pack(side="left", anchor="n", padx=(0, 10), pady=(2, 0))
            col = ttk.Frame(row)
            col.pack(side="left", fill="x")
            ttk.Label(col, text=head, style="Heading.TLabel").pack(fill="x")
            ttk.Label(col, text=text, wraplength=360, justify="left").pack(fill="x", pady=(2, 0))
        ttk.Separator(body).pack(fill="x", pady=(4, 8))
        for note in self.NOTES:
            ttk.Label(body, text=note, style="Muted.TLabel", wraplength=390, justify="left",
                      font=("Segoe UI", 9)).pack(fill="x", pady=(0, 5))
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(8, 0))
        btn = ttk.Button(buttons, text="Got it", command=w.destroy, style="Accent.TButton")
        btn.pack(side="right")
        if self.settings.help_at_start:
            def never():
                self.settings.help_at_start = False
                self.settings.save()
                w.destroy()
            ttk.Button(buttons, text="Don't show again", command=never).pack(side="right", padx=(0, 6))
        if at_start:
            ttk.Label(buttons, text="Shows each time GhostLobby starts.", style="Muted.TLabel",
                      font=("Segoe UI", 9)).pack(side="left")
        w.bind("<Return>", lambda e: w.destroy())
        w.bind("<Escape>", lambda e: w.destroy())
        w.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - w.winfo_height()) // 3
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        w.grab_set()
        btn.focus_set()
        return w

    def open_recordings(self):
        p = os.path.join(DATA, "recordings")
        os.makedirs(p, exist_ok=True)
        os.startfile(p)

    # ---------- misc ----------
    def _tick(self):
        if not self.busy:
            self.refresh()
            self.draw_times()
        now = datetime.now()
        self.root.after(60_000 - (now.second * 1000 + now.microsecond // 1000) + 50, self._tick)

    def on_close(self):
        if self.rec and self.rec.running:
            self.rec.stop()
        self.root.destroy()


class SettingsWindow:
    _open = None

    def __init__(self, app: "App"):
        if SettingsWindow._open is not None and SettingsWindow._open.winfo_exists():
            SettingsWindow._open.lift()
            return
        self.app = app
        w = self.win = SettingsWindow._open = tk.Toplevel(app.root)
        app.theme.window(w)
        w.title(f"{APP} - settings")
        w.resizable(False, False)
        w.transient(app.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both")

        ttk.Label(f, text="Updates", style="Heading.TLabel").pack(anchor="w")
        self.list_var = tk.BooleanVar(value=app.settings.auto_update_list)
        self.app_var = tk.BooleanVar(value=app.settings.check_app_updates)
        ttk.Checkbutton(f, text="Update the server list automatically (weekly)", variable=self.list_var,
                        command=self.save).pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(f, text="Check for new GhostLobby versions at start", variable=self.app_var,
                        command=self.save).pack(anchor="w", pady=(2, 0))
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Update server list now", command=self.update_list).pack(side="left")
        self.list_lbl = ttk.Label(row, text=self._list_text(), style="Muted.TLabel")
        self.list_lbl.pack(side="left", padx=8)

        ttk.Separator(f).pack(fill="x", pady=12)
        ttk.Label(f, text="Time", style="Heading.TLabel").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Time format:").pack(side="left")
        self.time_var = tk.StringVar(value=TIME_FORMATS[app.settings.time_format])
        tcb = ttk.Combobox(row, textvariable=self.time_var, values=list(TIME_FORMATS.values()),
                           state="readonly", width=20)
        tcb.pack(side="left", padx=8)
        tcb.bind("<<ComboboxSelected>>", lambda e: self.save())

        ttk.Separator(f).pack(fill="x", pady=12)
        ttk.Label(f, text="Help", style="Heading.TLabel").pack(anchor="w")
        self.help_var = tk.BooleanVar(value=app.settings.help_at_start)
        ttk.Checkbutton(f, text="Show the how-to when GhostLobby starts", variable=self.help_var,
                        command=self.save).pack(anchor="w", pady=(4, 0))

        ttk.Separator(f).pack(fill="x", pady=12)
        ttk.Label(f, text="Fix problems", style="Heading.TLabel").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Remove all blocks", command=self.remove_all).pack(side="left")
        ttk.Label(row, text="Deletes only GhostLobby's firewall rules.", style="Muted.TLabel").pack(side="left", padx=8)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Reset Windows log setting", command=self.reset_audit).pack(side="left")
        ttk.Label(row, text="Use if GhostLobby closed during a recording.", style="Muted.TLabel").pack(side="left", padx=8)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Open recordings folder", command=app.open_recordings).pack(side="left")

        ttk.Separator(f).pack(fill="x", pady=12)
        ttk.Label(f, text="About", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(f, text=f"GhostLobby {__version__}  -  License: GPL-3.0").pack(anchor="w", pady=(4, 0))
        ttk.Label(f, text="Blocks Call of Duty server locations with Windows Firewall rules. "
                          "Never touches the game.", style="Muted.TLabel", wraplength=420).pack(anchor="w", pady=(2, 0))
        links = ttk.Frame(f)
        links.pack(anchor="w", pady=(6, 0))
        for text, url in (("Repository", update.REPO_URL), ("Releases", update.RELEASES_URL)):
            l = ttk.Label(links, text=text, style="Link.TLabel", cursor="hand2")
            l.pack(side="left", padx=(0, 14))
            l.bind("<Button-1>", lambda e, u=url: os.startfile(u))
        ttk.Button(f, text="Close", command=w.destroy, style="Accent.TButton").pack(anchor="e", pady=(14, 0))
        w.bind("<Escape>", lambda e: w.destroy())
        w.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - w.winfo_width()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - w.winfo_height()) // 3
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _list_text(self) -> str:
        rl = self.app.rl
        return f"{len(rl.locations())} locations, from {rl.generated[:10]}" if rl else ""

    def save(self):
        self.app.settings.auto_update_list = self.list_var.get()
        self.app.settings.check_app_updates = self.app_var.get()
        self.app.settings.help_at_start = self.help_var.get()
        self.app.settings.time_format = next(k for k, v in TIME_FORMATS.items() if v == self.time_var.get())
        self.app.settings.save()
        self.app.refresh()
        self.app.draw_times()
        self.app.settings.save()

    def update_list(self):
        def run():
            self.app.rl = regions.update(DATA)
            self.app.root.after(0, self.app._data_ready)
            self.app.status(f"Server list updated: {len(self.app.rl.locations())} locations.")
            if self.win.winfo_exists():
                self.app.root.after(0, lambda: self.list_lbl.configure(text=self._list_text()))
        self.app.background(run, "Downloading the server list (about 30 seconds)...")

    def remove_all(self):
        if not self.app.admin:
            messagebox.showwarning(APP, "Start GhostLobby as administrator to remove blocks.", parent=self.win)
            return

        def run():
            firewall.clear()
            locs, prog = firewall.current()
            self.app.root.after(0, self.app._rules_loaded, locs, prog)
            self.app.status("All GhostLobby blocks removed. Restart the game.")
        self.app.background(run, "Removing blocks...")

    def reset_audit(self):
        if not self.app.admin:
            messagebox.showwarning(APP, "Start GhostLobby as administrator to do this.", parent=self.win)
            return
        if self.app.rec and self.app.rec.running:
            messagebox.showinfo(APP, "Stop the recording first.", parent=self.win)
            return
        restored = recorder.restore_stale(DATA)
        if not restored:
            recorder.disable_audit()
        self.app.status("Windows log setting reset.")


def main():
    no_admin = "--no-admin" in sys.argv
    if not is_admin() and not no_admin:
        if getattr(sys, "frozen", False):  # packaged .exe
            exe, args = sys.executable, ""
        else:
            exe = sys.executable.replace("python.exe", "pythonw.exe")
            args = f'"{os.path.abspath(sys.argv[0])}"'
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, args, None, 1)
        if rc > 32:
            return
        # The user said no to the prompt: open in view-only mode.
    root = tk.Tk()
    App(root, is_admin())
    root.mainloop()
