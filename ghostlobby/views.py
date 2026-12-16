"""The two drawn parts of the window: the sidebar and the location list."""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass, field
from tkinter import ttk
from typing import Callable

from .theme import Theme

FONT, BOLD, SMALL = ("Segoe UI", 10), ("Segoe UI Semibold", 10), ("Segoe UI", 9)


@dataclass
class Item:
    """One line of the sidebar."""
    id: str
    text: str
    note: str = ""


class Sidebar(tk.Canvas):
    WIDTH, ROW = 190, 32

    def __init__(self, parent, theme: Theme, on_select: Callable[[str], None]):
        self.t, self.p, self.on_select = theme, theme.p, on_select
        super().__init__(parent, width=theme.px(self.WIDTH), background=self.p["side"], highlightthickness=0, bd=0)
        self.top: list[Item] = []
        self.bottom: list[Item] = []
        self.selected = ""
        self._hits: list[tuple[int, int, str]] = []
        self._hover = ""
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._set_hover(""))

    def show(self, top: list[Item], bottom: list[Item], selected: str) -> None:
        self.top, self.bottom, self.selected = top, bottom, selected
        self.draw()

    def _at(self, y: int) -> str:
        return next((i for a, b, i in self._hits if a <= y < b), "")

    def _click(self, event) -> None:
        i = self._at(event.y)
        if i:
            self.on_select(i)

    def _move(self, event) -> None:
        self._set_hover(self._at(event.y))

    def _set_hover(self, i: str) -> None:
        if i != self._hover:
            self._hover = i
            self.configure(cursor="hand2" if i else "")
            self.draw()

    def draw(self) -> None:
        px, p = self.t.px, self.p
        self.delete("all")
        self._hits = []
        x = px(14)
        if self.t.logo:
            self.create_image(x, px(14), image=self.t.logo, anchor="nw")
            x += self.t.logo.width() + px(10)
        self.create_text(x, px(30), text="GhostLobby", anchor="w", fill=p["text"], font=("Segoe UI Semibold", 13))
        self._lines(self.top, px(62))
        self._lines(self.bottom, self.winfo_height() - px(self.ROW) * len(self.bottom) - px(10))

    def _lines(self, items: list[Item], y: int) -> None:
        px, p, row = self.t.px, self.p, self.t.px(self.ROW)
        for it in items:
            on = it.id == self.selected
            if on:
                self.create_image(px(8), y, anchor="nw",
                                  image=self.t.image("side_on", self.WIDTH - 16, self.ROW, 7, "raised"))
            color = p["text"] if on or it.id == self._hover else p["muted"]
            self.create_text(px(18), y + row // 2, text=it.text, anchor="w", fill=color, font=BOLD if on else FONT)
            if it.note:
                self.create_text(px(self.WIDTH - 18), y + row // 2, text=it.note, anchor="e", fill=p["muted"], font=SMALL)
            self._hits.append((y, y + row, it.id))
            y += row


class Scrollbar(ttk.Scrollbar):
    """Disappears when everything fits."""

    def set(self, first, last) -> None:
        super().set(first, last)
        self.state(["disabled" if float(first) <= 0 and float(last) >= 1 else "!disabled"])


@dataclass
class Row:
    id: str
    name: str
    place: str
    time: str
    quiet: bool
    ping: str
    state: str  # open, blocked, will_open, will_block

    @property
    def checked(self) -> bool:
        return self.state in ("blocked", "will_block")


@dataclass
class Section:
    """A region with a check box for all its rows. No id: only the rows are shown."""
    id: str
    title: str
    rows: list[Row] = field(default_factory=list)


class LocationList(ttk.Frame):
    """Check box list of locations (checked = blocked). A click anywhere on a row switches it."""
    ROW, HEAD, TITLE = 34, 34, 40
    COLUMNS = (("time", "Local time", 100), ("quiet", "Quiet now", 100), ("ping", "Ping", 100), ("state", "Status", 120))
    STATES = {"open": ("Open", "text"), "blocked": ("Blocked", "blocked"),
              "will_open": ("Will open", "change"), "will_block": ("Will block", "change")}

    def __init__(self, parent, theme: Theme, on_toggle: Callable[[str], None], on_section: Callable[[str], None]):
        super().__init__(parent)
        self.t, self.p = theme, theme.p
        self.on_toggle, self.on_section = on_toggle, on_section
        self.sections: list[Section] = []
        self.folded: set[str] = set()  # regions that show only their title
        self.empty = ""
        self._rows: list[tuple[int, int, Row]] = []
        self._titles: list[tuple[int, int, str]] = []
        self._x: dict[str, int] = {}
        self._height = 0
        self._cursor = ""  # row or region under the mouse, or chosen with the arrow keys
        opts = {"background": self.p["bg"], "highlightthickness": 0, "bd": 0}
        self.head = tk.Canvas(self, height=theme.px(self.HEAD), **opts)
        self.head.grid(row=0, column=0, sticky="ew")
        self.body = tk.Canvas(self, yscrollincrement=theme.px(17), takefocus=1, **opts)
        self.body.grid(row=1, column=0, sticky="nsew")
        self.bar = Scrollbar(self, orient="vertical", command=self.body.yview)
        self.bar.grid(row=1, column=1, sticky="ns", padx=(theme.px(4), theme.px(4)))
        self.body.configure(yscrollcommand=self.bar.set)
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)
        self.body.bind("<Configure>", lambda e: self.draw())
        self.body.bind("<Button-1>", self._click)
        self.body.bind("<Motion>", lambda e: self._point(self._hit(e.y)))
        self.body.bind("<Leave>", lambda e: self._point(""))
        self.body.bind("<MouseWheel>", self._wheel)
        self.body.bind("<Down>", lambda e: self._step(1))
        self.body.bind("<Up>", lambda e: self._step(-1))
        self.body.bind("<space>", lambda e: self._switch(self._cursor))
        self.body.bind("<Left>", lambda e: self._fold(self._cursor, True))
        self.body.bind("<Right>", lambda e: self._fold(self._cursor, False))

    # ---- input ----
    def _lines(self) -> list[tuple[int, int, str]]:
        """Everything that can be clicked, from top to bottom. Regions start with "R:"."""
        return sorted([(a, b, r.id) for a, b, r in self._rows] + [(a, b, "R:" + i) for a, b, i in self._titles])

    def _hit(self, y: int) -> str:
        y = self.body.canvasy(y)
        return next((i for a, b, i in self._lines() if a <= y < b), "")

    def _switch(self, line: str) -> None:
        if line.startswith("R:"):
            self.on_section(line[2:])
        elif line:
            self.on_toggle(line)

    def _click(self, event) -> None:
        self.body.focus_set()
        line = self._hit(event.y)
        if line.startswith("R:") and event.x < self._x["box"] - self.t.px(2):  # the arrow
            self._fold(line, line[2:] not in self.folded)
        else:
            self._switch(line)

    def _fold(self, line: str, fold: bool) -> None:
        if line.startswith("R:") and (line[2:] in self.folded) != fold:
            self.folded ^= {line[2:]}
            self.show(self.sections)

    def _wheel(self, event) -> None:
        if self.body.yview() != (0.0, 1.0):
            self.body.yview_scroll(-event.delta // 40, "units")
            self._point(self._hit(event.y))

    def _step(self, n: int) -> str:
        lines = self._lines()
        if lines:
            ids = [i for _, _, i in lines]
            i = ids.index(self._cursor) + n if self._cursor in ids else 0
            a, b, line = lines[max(0, min(i, len(ids) - 1))]
            self._point(line)
            top, h = self.body.canvasy(0), self.body.winfo_height()
            total = max(self._height, 1)
            if a < top:
                self.body.yview_moveto(a / total)
            elif b > top + h:
                self.body.yview_moveto((b - h + self.t.px(17)) / total)
        return "break"

    def _point(self, line: str) -> None:
        self._cursor = line
        hit = next(((a, b) for a, b, i in self._lines() if i == line), None)
        self.body.configure(cursor="hand2" if hit else "")
        if hit:
            self.body.coords("cursor", self.t.px(8), hit[0], self.body.winfo_width(), hit[1])
        self.body.itemconfigure("cursor", state="normal" if hit else "hidden")

    # ---- drawing ----
    def show(self, sections: list[Section], keep: bool = True) -> None:
        """keep: stay at the same scroll position."""
        self.sections = sections
        top = self.body.canvasy(0) if keep else 0
        self.draw()
        self.body.yview_moveto(top / max(self._height, self.body.winfo_height(), 1))

    def draw(self) -> None:
        px, p, c = self.t.px, self.p, self.body
        w = max(c.winfo_width(), px(640))
        right = w - px(6)
        self._x = {"box": px(40 if any(s.id for s in self.sections) else 20)}
        for key, _, width in reversed(self.COLUMNS):  # centers, from the right edge
            self._x[key] = right - px(width) // 2
            right -= px(width)

        h = self.head
        h.delete("all")
        h.create_text(px(20), px(16), text="Location (checked = blocked)", anchor="w", fill=p["muted"], font=SMALL)
        for key, title, _ in self.COLUMNS:
            h.create_text(self._x[key], px(16), text=title, fill=p["muted"], font=SMALL)
        h.create_line(px(20), px(self.HEAD) - 1, w - px(6), px(self.HEAD) - 1, fill=p["line"])

        c.delete("all")
        self._rows, self._titles = [], []
        c.create_rectangle(0, 0, 0, 0, fill=p["hover"], outline="", state="hidden", tags="cursor")
        y = px(4)
        for s in self.sections:
            if s.id:
                y = self._title(s, y)
            if s.id not in self.folded:
                for r in s.rows:
                    y = self._row(r, y, px(26) if s.id else 0)
                y += px(8)
        if not self._rows and not self._titles and self.empty:
            c.create_text(self._x["box"], px(30), text=self.empty, anchor="nw", fill=p["muted"], font=FONT,
                          width=w - px(60))
        self._height = y + px(6)
        c.configure(scrollregion=(0, 0, w, max(self._height, c.winfo_height())))
        if self._cursor:
            self._point(self._cursor)

    def _title(self, s: Section, y: int) -> int:
        c, px, p = self.body, self.t.px, self.p
        h = px(self.TITLE)
        mid = y + h // 2
        n = sum(r.checked for r in s.rows)
        c.create_image(px(24), mid, image=self.t.fold(s.id not in self.folded))
        c.create_image(self._x["box"], mid, anchor="w", image=self.t.check("on" if n == len(s.rows) else "part" if n else "off"))
        c.create_text(self._x["box"] + px(28), mid, text=s.title, anchor="w", fill=p["text"], font=("Segoe UI Semibold", 11))
        c.create_text(self._x["state"], mid, text=f"{n} of {len(s.rows)} blocked", fill=p["muted"], font=SMALL)
        self._titles.append((y, y + h, s.id))
        return y + h

    def _row(self, r: Row, y: int, indent: int) -> int:
        c, px, p = self.body, self.t.px, self.p
        h = px(self.ROW)
        mid = y + h // 2
        x = self._x["box"] + indent
        c.create_image(x, mid, anchor="w", image=self.t.check("on" if r.checked else "off"))
        # Quiet hours stay green when blocked, so the location is easy to find and uncheck.
        color = p["quiet"] if r.quiet else p["muted"] if r.checked else p["text"]
        name = c.create_text(x + px(28), mid, text=r.name, anchor="w", fill=color, font=FONT)
        if r.place:
            c.create_text(c.bbox(name)[2] + px(8), mid, text=r.place, anchor="w", fill=p["muted"], font=SMALL)
        c.create_text(self._x["time"], mid, text=r.time, fill=p["quiet"] if r.quiet else p["text"], font=FONT)
        if r.quiet:
            c.create_text(self._x["quiet"], mid, text="quiet", fill=p["quiet"], font=BOLD)
        c.create_text(self._x["ping"], mid, text=r.ping, font=FONT,
                      fill=p["text"] if r.ping[:1].isdigit() else p["muted"])
        text, color = self.STATES[r.state]
        c.create_text(self._x["state"], mid, text=text, fill=p[color], font=BOLD if r.state.startswith("will") else FONT)
        self._rows.append((y, y + h, r))
        return y + h
