"""GhostLobby window (tkinter)."""

from __future__ import annotations

import ctypes
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import zlib
from datetime import datetime
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, ttk

from . import __version__, firewall, game, recorder, regions, theme, update, views, zones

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


def _unknown_label(row: dict) -> str:
    """Explains common connections that are not Call of Duty game servers."""
    ports = [int(p) for p in row.get("ports", []) if str(p).isdigit()]
    if row.get("proto") == "udp" and ports and all(27000 <= p <= 27200 for p in ports):
        return "Steam relay (not a game server)"
    if row.get("ip", "").startswith("104.") and 16 <= int(row["ip"].split(".")[1]) <= 31:  # 104.16.0.0/12
        return "Cloudflare (not a game server)"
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


COUNTRIES = {
    "US": "United States", "CA": "Canada", "MX": "Mexico", "BR": "Brazil", "CL": "Chile", "AR": "Argentina",
    "GB": "United Kingdom", "FR": "France", "BE": "Belgium", "NL": "Netherlands", "ES": "Spain", "IE": "Ireland",
    "DE": "Germany", "CH": "Switzerland", "IT": "Italy", "PL": "Poland", "AT": "Austria", "LU": "Luxembourg",
    "RO": "Romania", "BG": "Bulgaria", "UA": "Ukraine", "FI": "Finland", "SE": "Sweden", "DK": "Denmark",
    "NO": "Norway", "QA": "Qatar", "SA": "Saudi Arabia", "IL": "Israel", "AE": "UAE", "BH": "Bahrain",
    "ZA": "South Africa", "JP": "Japan", "KR": "South Korea", "HK": "Hong Kong", "SG": "Singapore",
    "IN": "India", "ID": "Indonesia", "MY": "Malaysia", "TW": "Taiwan", "TH": "Thailand", "AU": "Australia",
    "NZ": "New Zealand",
}


def _place(l: regions.Location) -> str:
    """Country next to the name, unless the name already says it."""
    country = COUNTRIES.get(l.country, l.country)
    return "" if country == l.name or l.name.startswith(("US ", "Canada ")) else country


def ping_ms(host: str) -> int | None:
    """Best round trip in ms. "tcp:" hosts don't answer pings, so a connection is timed there."""
    if host.startswith("tcp:"):
        times = []
        try:
            addr = socket.getaddrinfo(host[4:], 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
            for _ in range(3):
                t = time.perf_counter()
                with socket.create_connection(addr, timeout=1.5):
                    times.append(time.perf_counter() - t)
        except OSError:
            pass
        return max(round(min(times) * 1000), 1) if times else None
    r = subprocess.run(["ping", "-n", "3", "-w", "1000", host], capture_output=True, text=True,
                       creationflags=NO_WINDOW, errors="replace")
    ms = re.findall(r"[=<](\d+)\s*ms", r.stdout)
    return min(int(x) for x in ms) if ms else None


class Settings:
    def __init__(self):
        self.path = os.path.join(DATA, "settings.json")
        self.game_path = ""
        self.all_programs = False
        self.help_at_start = True
        self.time_format = "windows"
        self.unfinished: list[str] | None = None  # blocks of an Apply that has not finished
        self.applied_list = 0  # checksum of the addresses that were applied
        self.platform = "Steam"
        self.auto_update_list = True
        self.check_app_updates = True
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.game_path = d.get("game_path", "")
            self.all_programs = bool(d.get("all_programs", False))
            self.help_at_start = bool(d.get("help_at_start", True))
            self.unfinished = d.get("unfinished")
            self.applied_list = d.get("applied_list", 0)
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
                       "help_at_start": self.help_at_start, "time_format": self.time_format,
                       "unfinished": self.unfinished, "applied_list": self.applied_list, "platform": self.platform,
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
        self.applied_program: str | None = None
        self.mine: list[str] | None = None  # locations from recordings, read when needed
        self._sums = 0  # checksum of the blocked addresses in the current server list
        self.view = "all"  # what the sidebar has selected
        self.page = "locations"
        self.pings: dict[str, str] = {}
        self.rec: recorder.Recorder | None = None
        self.busy = False
        self.writing = False  # firewall rules are being written
        self.closing = False  # close the window when writing is done
        self.theme = getattr(root, "_gl_theme", None) or theme.Theme(root)
        root._gl_theme = self.theme
        self.pal = self.theme.p

        root.title(APP)
        px = self.theme.px
        w, h = min(px(1120), root.winfo_screenwidth() - px(40)), min(px(740), root.winfo_screenheight() - px(100))
        root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{max((root.winfo_screenheight() - h) // 2 - px(30), 0)}")
        root.minsize(min(px(980), w), min(px(600), h))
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
            self.root.after(800, lambda: self.show_help("Welcome to GhostLobby"))

    # ---------- layout ----------
    def _build(self):
        px = self.theme.px
        self.side = views.Sidebar(self.root, self.theme, self.select)
        self.side.pack(side="left", fill="y")

        dock = ttk.Frame(self.root, style="Dock.TFrame", padding=(px(20), px(12)))
        dock.pack(side="bottom", fill="x")
        self.apply_btn = ttk.Button(dock, text="Apply", command=self.apply, style="Dock.Accent.TButton")
        self.apply_btn.pack(side="right")
        self.reset_btn = ttk.Button(dock, text="Reset", command=self.reset, style="Dock.TButton")
        self.reset_btn.pack(side="right", padx=px(8))
        self.info_var = tk.StringVar()
        texts = ttk.Frame(dock, style="Dock.TFrame", height=px(44))
        texts.pack(side="left", fill="x", expand=True)
        ttk.Label(texts, textvariable=self.info_var, style="Dock.TLabel").pack(anchor="w")
        self.status_var = tk.StringVar(value="" if self.admin else
                                       "Not running as administrator: you can look, but Apply and Recorder don't work.")
        line = ttk.Label(texts, textvariable=self.status_var, style="DockMuted.TLabel")

        def show_status(*_):  # no empty line when there's nothing to say
            if self.status_var.get():
                line.pack(anchor="w")
            else:
                line.pack_forget()
        self.status_var.trace_add("write", show_status)
        show_status()

        self.pages = {"locations": self._build_locations(), "recorder": self._build_recorder(),
                      "settings": SettingsPage(self)}
        self.pages["locations"].pack(fill="both", expand=True)
        self.root.bind("<Control-f>", lambda e: self.find_entry.focus_set())

    def _page(self, title: str = "", text: str = "") -> tuple[ttk.Frame, ttk.Frame, tk.StringVar, tk.StringVar]:
        """An empty page with a title, a line of text and room for buttons on the right."""
        px = self.theme.px
        f = ttk.Frame(self.root)
        top = ttk.Frame(f, padding=(px(20), px(18), px(20), px(10)))
        top.pack(fill="x")
        title_var, text_var = tk.StringVar(value=title), tk.StringVar(value=text)
        f.title_var = title_var  # a label loses its text when nothing else holds the variable
        ttk.Label(top, textvariable=title_var, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        bar = ttk.Frame(top)
        bar.grid(row=0, column=1, sticky="e")
        ttk.Label(top, textvariable=text_var, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(px(2), 0))
        top.columnconfigure(0, weight=1)
        return f, bar, title_var, text_var

    def _build_locations(self):
        px = self.theme.px
        f, bar, self.title_var, self.sub_var = self._page()
        self.find_var = tk.StringVar()
        self.find_var.trace_add("write", lambda *a: self.refresh(keep=False))
        ttk.Label(bar, text="Find", style="Muted.TLabel").pack(side="left", padx=(0, px(6)))
        self.find_entry = ttk.Entry(bar, textvariable=self.find_var, width=16)
        self.find_entry.pack(side="left", padx=(0, px(12)))
        self.find_entry.bind("<Escape>", lambda e: self.find_var.set(""))
        ttk.Button(bar, text="Test ping", command=self.test_ping).pack(side="left")
        ttk.Button(bar, text="Block all", command=self.block_all).pack(side="left", padx=px(6))
        ttk.Button(bar, text="Unblock all", command=self.unblock_all).pack(side="left")
        self.list = views.LocationList(f, self.theme, self.toggle, self.toggle_section)
        self.list.pack(fill="both", expand=True)
        return f

    def _build_recorder(self):
        px = self.theme.px
        f, bar, _, self.rec_var = self._page(
            "Recorder", "Start recording first. Then start the game and search for a match.")
        ttk.Button(bar, text="Open folder", command=self.open_recordings).pack(side="left", padx=px(8))
        self.rec_btn = ttk.Button(bar, text="Start recording", command=self.toggle_record, style="Accent.TButton")
        self.rec_btn.pack(side="left")

        box = ttk.Frame(f, padding=(px(14), 0, px(4), 0))
        box.pack(fill="both", expand=True)
        cols = ("location", "result", "proto", "ports", "program", "last")
        self.rtree = ttk.Treeview(box, columns=cols, selectmode="browse")
        self.rtree.heading("#0", text="Server IP", anchor="w")
        self.rtree.column("#0", width=px(150))
        for c, t, w in (("location", "Location", 230), ("result", "Result", 110), ("proto", "Type", 50),
                        ("ports", "Ports", 110), ("program", "Program", 100), ("last", "Last seen", 80)):
            self.rtree.heading(c, text=t, anchor="w")
            self.rtree.column(c, width=px(w), anchor="w")
        sb = views.Scrollbar(box, orient="vertical", command=self.rtree.yview)
        self.rtree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=px(4))
        self.rtree.pack(side="left", fill="both", expand=True)
        self.rtree.tag_configure("blocked", foreground=self.pal["blocked"])
        return f

    # ---------- sidebar ----------
    def select(self, item: str):
        if item == "help":
            self.show_help()
            return
        page = item if item in ("recorder", "settings") else "locations"
        if page != self.page:
            self.pages[self.page].pack_forget()
            self.pages[page].pack(fill="both", expand=True)
            self.page = page
        if page == "locations":
            self.view = item
            if self.find_var.get():
                self.find_var.set("")
        self.refresh(keep=False)

    def _draw_side(self, quiet: list[str], mine: list[str]):
        item = views.Item
        top = [item("all", "All locations", str(len(self.rl.locations())) if self.rl else ""),
               item("quiet", "Quiet now", str(len(quiet)) if quiet else ""),
               item("mine", "From recordings", str(len(mine)) if mine else "")]
        bottom = [item("recorder", "Recorder", "on" if self.rec and self.rec.running else ""),
                  item("settings", "Settings"), item("help", "Help")]
        self.side.show(top, bottom, self.view if self.page == "locations" else self.page)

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
            self.status("Downloading the server list (about 30 seconds)...")
            self._download()
        locs, program = firewall.current()
        self.root.after(0, self._rules_loaded, locs, program)
        self.root.after(0, self._check_unfinished)
        if self.settings.check_app_updates:
            try:
                tag = update.newer_version()
                if tag:
                    self.root.after(1500, self.status_var.set,
                                    f"GhostLobby {tag} is available. Open Settings to download it.")
            except Exception:
                pass  # offline: try again next start
        if self.rl.outdated or (self.settings.auto_update_list and self._list_age_days() >= 7):
            try:
                self.status("Updating the server list...")
                self._download()
                self.status("Server list updated.")
            except Exception:
                self.status("The server list couldn't be updated. GhostLobby tries again at the next start.")

    def _download(self):
        """Gets a new server list. Runs in the background."""
        rl = regions.update(DATA)
        self.rl = rl
        self.root.after(0, self._data_ready)
        if rl.missing:
            self.root.after(500, self.status_var.set, f"Server list incomplete: {', '.join(rl.missing)} couldn't be "
                                                      "reached. Update it again in Settings.")

    def _list_age_days(self) -> int:
        try:
            t = datetime.strptime(self.rl.generated, "%Y-%m-%dT%H:%M:%SZ")
            return (datetime.utcnow() - t).days
        except (ValueError, AttributeError):
            return 999

    def _rules_loaded(self, locs, program):
        self.applied = set(locs)
        self.applied_program = program
        self._sums = self._checksum(self.applied)
        self.pending = set(locs)
        if program == "" and locs:
            self.all_var.set(True)
        self.status_var.set("" if self.settings.game_path or self.all_var.get() else
                            "The game wasn't found. Choose cod.exe in Settings.")
        self.refresh()

    def _check_unfinished(self):
        """The last Apply was cut off (PC shut down, app ended): some locations may still be open."""
        wanted = self.settings.unfinished
        if wanted is None or not self.rl:
            return
        self.pending = set(wanted) & {l.id for l in self.rl.locations()}
        self.refresh()
        messagebox.showwarning(APP, "The last Apply didn't finish, so some locations may not be blocked.\n\n"
                                    "Your choices are selected again. Click Apply.")

    def _checksum(self, ids: set[str]) -> int:
        if not self.rl:
            return 0
        return zlib.crc32(json.dumps([sorted(l.ranges) for l in self.rl.locations() if l.id in ids]).encode())

    def _needs_apply(self) -> bool:
        """The blocks in Windows are older than the server list or the game path in Settings."""
        if not self.applied or not self.rl:
            return False
        program = "" if self.all_var.get() else self.settings.game_path
        return (self.settings.applied_list != self._sums
                or (self.applied_program or "").lower() != (program or "").lower())

    def write_rules(self, blocks: dict[str, list[str]], program: str | None, msg: str, done: str):
        """Writes the rules in the background. The window stays open until all of them are written."""
        if not self.busy:
            self.writing = True
            self._draw_dock()
            self.settings.unfinished = sorted(blocks)
            self.settings.save()

        def run():
            error, state = "", None
            try:
                firewall.apply(blocks, program)
            except Exception as ex:
                error = str(ex) or type(ex).__name__
            try:
                state = firewall.current()
                if blocks and not error and not firewall.is_on():
                    error = ("Windows Firewall is turned off, so the blocks do nothing. Turn it on in Windows "
                             "Security > Firewall & network protection. An antivirus may have turned it off.")
            except Exception as ex:
                error = error or str(ex)
            self.root.after(0, self._rules_written, set(blocks), state, error, done)
        self.background(run, msg)

    def _rules_written(self, wanted: set[str], state, error: str, done: str):
        self.writing = False
        if state:
            self._rules_loaded(*state)
        if not error and self.applied != wanted:
            error = "Windows Firewall doesn't show all the blocks."
        if error:
            self.closing = False
            self.pending = wanted
            self.refresh()
            self.status_var.set("Apply failed: some blocks are not active. Click Apply again.")
            messagebox.showerror(APP, f"Some or all blocks are not active.\n\n{error}\n\nThen click Apply again.")
            return
        self.settings.unfinished = None
        self.settings.applied_list = self._sums
        self.settings.save()
        self.refresh()
        n = len(self.applied)
        self.status_var.set(done.format(n=f"{n} location{'s' if n != 1 else ''}"))
        if self.closing:
            self.on_close()

    def _data_ready(self):
        self.lookup = regions.Lookup(self.rl)
        self.mine = None
        self._sums = self._checksum(self.applied)
        self.refresh()

    # ---------- location list ----------
    def refresh(self, keep: bool = True):
        """Draws the sidebar, the list and the bottom bar. keep: stay at the same scroll position."""
        if not self.rl:
            self._draw_side([], [])
            return
        if self.mine is None:
            self.mine = self._my_locations()
        h24 = self.h24
        locs = {l.id: l for l in self.rl.locations()}
        quiet = sorted((i for i in locs if zones.is_quiet(i)), key=_night_distance)
        self._draw_side(quiet, self.mine)

        def row(l: regions.Location) -> views.Row:
            t = zones.local_time(l.id)
            blocked, applied = l.id in self.pending, l.id in self.applied
            state = ("blocked" if applied else "will_block") if blocked else ("will_open" if applied else "open")
            return views.Row(l.id, l.name, _place(l), fmt_time(t, h24) if t else "", bool(zones.is_quiet(l.id)),
                             self.pings.get(l.id, ""), state)

        find = self.find_var.get().strip().lower()
        hint = "Check a location to block it. Green means it's quiet there now (2 to 7 at night)."
        empty = ""
        if find:
            names = {r.id: r.name for r in self.rl.regions}
            found = [l for l in locs.values()
                     if find in f"{l.name} {COUNTRIES.get(l.country, '')} {names[l.region_id]}".lower()]
            title, sub = "Search", f"{len(found)} location{'s' if len(found) != 1 else ''} found."
            empty = "No location with that name. Try a city, a country or a region."
            sections = [views.Section("", "", [row(l) for l in found])]
        elif self.view == "quiet":
            title, sub = "Quiet now", "It's the middle of the night there. The emptiest hours are at the top."
            empty = "No location has quiet hours right now. Check again in an hour."
            sections = [views.Section("", "", [row(locs[i]) for i in quiet])]
        elif self.view == "mine":
            title, sub = "From recordings", "Locations your game connected to while you were recording."
            empty = "Nothing here yet. Open Recorder, start a recording, then start the game and search for a match."
            sections = [views.Section("", "", [row(locs[i]) for i in self.mine if i in locs])]
        else:
            title, sub = "All locations", hint
            sections = [views.Section(r.id, r.name, [row(l) for l in r.locations]) for r in self.rl.regions]
        self.title_var.set(title)
        self.sub_var.set(sub)
        self.list.empty = empty
        self.list.show(sections, keep)
        self._draw_dock()

    def _draw_dock(self):
        n, total = len(self.pending ^ self.applied), len(self.rl.locations())
        blocked = len(self.applied)
        text = f"{blocked} blocked, {total - blocked} open" if blocked else "Nothing is blocked"
        if not n and self._needs_apply():
            text += ". Click Apply to update your blocks"
        self.info_var.set(text)
        label = "Applying..." if self.writing else f"Apply {n} change{'s' if n != 1 else ''}" if n else "Apply"
        self.apply_btn.configure(text=label, state="disabled" if self.writing else "normal")
        self.reset_btn.configure(state="normal" if n and not self.writing else "disabled")

    def toggle(self, loc_id: str):
        self.pending ^= {loc_id}
        self.refresh()

    def toggle_section(self, region_id: str):
        r = next(x for x in self.rl.regions if x.id == region_id)
        ids = {l.id for l in r.locations}
        self.pending = self.pending - ids if ids <= self.pending else self.pending | ids
        self.refresh()

    def _shown(self) -> set[str]:
        """Locations in the list right now: Block all and Unblock all work on these."""
        return {r.id for s in self.list.sections for r in s.rows}

    def block_all(self):
        self.pending = self.pending | self._shown()
        self.refresh()

    def unblock_all(self):
        self.pending = self.pending - self._shown()
        self.refresh()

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

    def reset(self):
        self.pending = set(self.applied)
        self.refresh()

    def apply(self):
        if not self.admin:
            messagebox.showwarning(APP, "Start the app as administrator to change firewall rules.")
            return
        if not self.rl:
            return
        program = None if self.all_var.get() else (self.settings.game_path or None)
        if not program and not self.all_var.get():
            self.select("settings")
            messagebox.showwarning(APP, "Choose cod.exe first, or turn on 'Block for all programs'.")
            return
        blocks = {l.id: l.ranges for l in self.rl.locations() if l.id in self.pending}
        if self.rl and len(blocks) == len(self.rl.locations()):
            if not messagebox.askyesno(APP, "All locations are blocked, so the game won't find a data center.\n\nApply anyway?"):
                return

        self.write_rules(blocks, program, "Applying... keep GhostLobby open until this is done.",
                         "Applied. {n} blocked. Restart the game if it is open.")

    def toggle_all(self):
        self.settings.all_programs = self.all_var.get()
        self._game_changed()

    def _game_changed(self):
        self.settings.save()
        self.path_var.set(self.settings.game_path)
        if self.rl:
            self._draw_dock()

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
            self.status_var.set(f"cod.exe was not found for {platform}. Use Choose cod.exe.")
            return
        self.settings.game_path = p
        self._game_changed()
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
            self._game_changed()

    def test_ping(self):
        if not self.rl:
            return

        def run():
            hosts = {l.id: regions.ping_hosts(l.id) for l in self.rl.locations()}
            with ThreadPoolExecutor(16) as ex:
                jobs = {i: ex.submit(ping_ms, h[0]) for i, h in hosts.items() if h}
                pings = {i: "-" for i in hosts}
                for i, job in jobs.items():
                    ms = job.result()
                    pings[i] = f"{ms} ms" if ms is not None else "no reply"
            self.pings = pings
            self.root.after(0, self.refresh)
            self.status("Ping test done. A dash means there's no test server in that place.")
        self.background(run, "Testing ping...")

    # ---------- recorder ----------
    def toggle_record(self):
        if self.rec and self.rec.running:
            path = self.rec.stop()
            self.rec_btn.configure(text="Start recording")
            self.rec_var.set(f"Saved as {os.path.basename(path)}.csv. Its locations are now under From recordings.")
            self._show_rows()
            self.mine = None
            self.refresh()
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
        self.rec_var.set("Recording. Start the game and search for a match.")
        self.refresh()

    def _show_rows(self):
        if not self.rec:
            return
        rows = self.rec.rows()
        self.rtree.delete(*self.rtree.get_children())
        for s in rows:
            if s["blocked"] and not s["allowed"]:
                res, tags = f"blocked x{s['blocked']}", ("blocked",)
            elif s["blocked"]:
                res, tags = f"open {s['allowed']}, blocked {s['blocked']}", ("blocked",)
            else:
                res, tags = f"open x{s['allowed']}", ()
            self.rtree.insert("", "end", text=s["ip"], tags=tags,
                              values=(s["location"] or _unknown_label(s), res, s["proto"], " ".join(s["ports"]),
                                      s["program"], s["last"]))
        if self.rec.running:
            msg = f"Recording: {len(rows)} server{'s' if len(rows) != 1 else ''} so far."
            if self.rec.error:
                msg += f"  Problem: {self.rec.error}"
            self.rec_var.set(msg)

    STEPS = [
        ("Record once", "In Recorder, click Start recording before you start the game. "
                        "Start the game, search for DMZ, and stop the recording once you're in a match."),
        ("Open one quiet location", "In All locations, click Block all. Then go to From recordings and uncheck "
                                    "one location that's quiet now (green). Click Apply."),
        ("Play", "Restart the game and search again."),
    ]
    NOTES = [
        "You only record once. Next time, do steps 2 and 3.",
        "Open one location at a time. With several open, the game picks the busiest.",
        "\"Unable to connect to a data center\" means that location is too far for your game. Uncheck one more and click Apply.",
        "For solo lobbies, turn Squad Fill off in the game before you search.",
        "Blocks stay on after you close GhostLobby. To remove them, click Unblock all in All locations, then Apply.",
    ]

    def show_help(self, title: str = "How to use GhostLobby"):
        px = self.theme.px
        w = tk.Toplevel(self.root)
        w.withdraw()
        w.title(APP)
        w.resizable(False, False)
        w.transient(self.root)
        self.theme.window(w)
        body = ttk.Frame(w, padding=(px(28), px(22)))
        body.pack(fill="both")
        ttk.Label(body, text=title, style="Title.TLabel").pack(anchor="w", pady=(0, px(14)))
        for n, (head, text) in enumerate(self.STEPS, 1):
            row = ttk.Frame(body)
            row.pack(fill="x", pady=(0, px(12)))
            ttk.Label(row, text=str(n), image=self.theme.image("step", 26, 26, 13, "raised"), compound="center",
                      style="Step.TLabel").pack(side="left", anchor="n", padx=(0, px(12)))
            col = ttk.Frame(row)
            col.pack(side="left", fill="x")
            ttk.Label(col, text=head, style="Step.TLabel").pack(anchor="w")
            ttk.Label(col, text=text, wraplength=px(400), justify="left").pack(anchor="w", pady=(px(2), 0))
        ttk.Frame(body, height=1, style="Line.TFrame").pack(fill="x", pady=(px(4), px(12)))
        for note in self.NOTES:
            ttk.Label(body, text=note, style="Muted.TLabel", wraplength=px(438), justify="left").pack(
                anchor="w", pady=(0, px(6)))
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(px(12), 0))
        btn = ttk.Button(buttons, text="Got it", command=w.destroy, style="Accent.TButton")
        btn.pack(side="right")
        if self.settings.help_at_start:
            def never():
                self.settings.help_at_start = False
                self.settings.save()
                self.pages["settings"].help_var.set(False)
                w.destroy()
            ttk.Button(buttons, text="Don't show at start", command=never).pack(side="right", padx=(0, px(8)))
        w.bind("<Return>", lambda e: w.destroy())
        w.bind("<Escape>", lambda e: w.destroy())
        w.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - w.winfo_reqheight()) // 3
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        w.deiconify()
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
        now = datetime.now()
        self.root.after(60_000 - (now.second * 1000 + now.microsecond // 1000) + 50, self._tick)

    def on_close(self):
        if self.writing:  # closing now would leave some locations open
            self.closing = True
            self.status_var.set("Still applying. GhostLobby closes by itself when it's done.")
            return
        if self.rec and self.rec.running:
            self.rec.stop()
        self.root.destroy()


class SettingsPage(ttk.Frame):
    """Everything that isn't needed for each match, in two columns."""

    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        px, st = app.theme.px, app.settings
        self.list_var = tk.BooleanVar(value=st.auto_update_list)
        self.app_var = tk.BooleanVar(value=st.check_app_updates)
        self.help_var = tk.BooleanVar(value=st.help_at_start)
        self.time_var = tk.StringVar(value=TIME_FORMATS[st.time_format])
        app.all_var = tk.BooleanVar(value=st.all_programs)
        app.path_var = tk.StringVar()
        app.platform_var = tk.StringVar(value=st.platform)

        ttk.Label(self, text="Settings", style="Title.TLabel", padding=(px(20), px(18), 0, px(14))).pack(anchor="w")
        cols = ttk.Frame(self, padding=(px(20), 0))
        cols.pack(fill="both", expand=True)
        left, right = ttk.Frame(cols), ttk.Frame(cols)
        left.grid(row=0, column=0, sticky="new")
        right.grid(row=0, column=1, sticky="new", padx=(px(40), 0))
        cols.columnconfigure((0, 1), weight=1, uniform="half")
        wrap = px(340)

        def group(parent, title: str) -> ttk.Frame:
            f = ttk.Frame(parent)
            f.pack(fill="x", pady=(0, px(24)))
            ttk.Label(f, text=title, style="Heading.TLabel").pack(anchor="w", pady=(0, px(6)))
            return f

        def note(parent, text: str) -> ttk.Label:
            label = ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=wrap, justify="left")
            label.pack(anchor="w", pady=(px(4), 0))
            return label

        def row(parent, top: int = 8) -> ttk.Frame:
            f = ttk.Frame(parent)
            f.pack(fill="x", pady=(px(top), 0))
            return f

        g = group(left, "Game")
        ttk.Entry(g, textvariable=app.path_var, state="readonly").pack(fill="x")
        cb = ttk.Combobox(row(g), textvariable=app.platform_var, values=game.PLATFORMS, state="readonly", width=24)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: app.set_platform())
        r = row(g)
        ttk.Button(r, text="Find game", command=app.find_game).pack(side="left")
        ttk.Button(r, text="Choose cod.exe", command=app.browse_game).pack(side="left", padx=px(8))
        ttk.Checkbutton(row(g), text="Block for all programs", variable=app.all_var,
                        command=app.toggle_all).pack(anchor="w")
        note(g, "Turn this on only if blocks don't work, for example with the Xbox app. Then click Apply.")

        g = group(left, "Display")
        r = row(g, 0)
        ttk.Label(r, text="Time format").pack(side="left", padx=(0, px(10)))
        tcb = ttk.Combobox(r, textvariable=self.time_var, values=list(TIME_FORMATS.values()), state="readonly", width=20)
        tcb.pack(side="left")
        tcb.bind("<<ComboboxSelected>>", lambda e: self.save())
        ttk.Checkbutton(row(g), text="Show the how-to when GhostLobby starts", variable=self.help_var,
                        command=self.save).pack(anchor="w")

        g = group(right, "Updates")
        ttk.Checkbutton(g, text="Update the server list every week", variable=self.list_var,
                        command=self.save).pack(anchor="w")
        ttk.Checkbutton(g, text="Check for new GhostLobby versions", variable=self.app_var,
                        command=self.save).pack(anchor="w")
        ttk.Button(row(g), text="Update server list now", command=self.update_list).pack(side="left")
        self.list_lbl = note(g, "")

        g = group(right, "Fix problems")
        r = row(g, 0)
        ttk.Button(r, text="Remove all blocks", command=self.remove_all).pack(side="left")
        ttk.Button(r, text="Clear recordings", command=self.clear_recordings).pack(side="left", padx=px(8))
        ttk.Button(row(g), text="Reset Windows log setting", command=self.reset_audit).pack(side="left")
        note(g, "Remove all blocks deletes only GhostLobby's firewall rules. Reset the log setting if "
                "GhostLobby closed during a recording.")

        g = group(right, "About")
        ttk.Label(g, text=f"GhostLobby {__version__}, GPL-3.0 license").pack(anchor="w")
        note(g, "Uses Windows Firewall only. It never touches the game.")
        r = row(g, 6)
        for text, url in (("Repository", update.REPO_URL), ("Releases", update.RELEASES_URL)):
            link = ttk.Label(r, text=text, style="Link.TLabel", cursor="hand2")
            link.pack(side="left", padx=(0, px(16)))
            link.bind("<Button-1>", lambda e, u=url: os.startfile(u))
        self.bind("<Map>", lambda e: self.list_lbl.configure(text=self._list_text()))

    def _list_text(self) -> str:
        rl = self.app.rl
        return f"{len(rl.locations())} locations, updated {rl.generated[:10]}" if rl else "Not downloaded yet"

    def save(self):
        st = self.app.settings
        st.auto_update_list = self.list_var.get()
        st.check_app_updates = self.app_var.get()
        st.help_at_start = self.help_var.get()
        st.time_format = next(k for k, v in TIME_FORMATS.items() if v == self.time_var.get())
        st.save()
        self.app.refresh()

    def update_list(self):
        def run():
            self.app._download()
            self.app.status(f"Server list updated: {len(self.app.rl.locations())} locations.")
            self.app.root.after(0, lambda: self.list_lbl.configure(text=self._list_text()))
        self.app.background(run, "Downloading the server list (about 30 seconds)...")

    def remove_all(self):
        if not self.app.admin:
            messagebox.showwarning(APP, "Start GhostLobby as administrator to remove blocks.")
            return

        self.app.write_rules({}, None, "Removing blocks...", "All GhostLobby blocks removed. Restart the game.")

    def clear_recordings(self):
        if self.app.rec and self.app.rec.running:
            messagebox.showinfo(APP, "Stop the recording first.")
            return
        folder = os.path.join(DATA, "recordings")
        try:
            files = [f for f in os.listdir(folder) if f.startswith("recording-") and f.endswith((".csv", ".json"))]
        except OSError:
            files = []
        if not files:
            messagebox.showinfo(APP, "There are no recordings.")
            return
        if not messagebox.askyesno(APP, f"Delete all {len(files) // 2 or len(files)} recordings? This can't be undone.\n\n"
                                        "Afterwards, record once again with nothing blocked."):
            return
        for f in files:
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
        self.app.mine = None
        self.app.refresh()
        self.app.status("Recordings deleted. Record once again with nothing blocked.")

    def reset_audit(self):
        if not self.app.admin:
            messagebox.showwarning(APP, "Start GhostLobby as administrator to do this.")
            return
        if self.app.rec and self.app.rec.running:
            messagebox.showinfo(APP, "Stop the recording first.")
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
    try:  # sharp text on displays set to 125% and more
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    App(root, is_admin())
    root.mainloop()
