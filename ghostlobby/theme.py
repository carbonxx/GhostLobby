"""Light and dark look that follows the Windows app theme setting."""

from __future__ import annotations

import base64
import ctypes
import os
import struct
import sys
import tkinter as tk
import winreg
import zlib
from tkinter import font as tkfont
from tkinter import ttk

# Neutral grays with a white "ghost" accent. Color only means something: green = quiet hours,
# red = blocked, yellow = not applied yet.
LIGHT = {
    "bg": "#f7f7f8", "side": "#ececee", "surface": "#ffffff", "raised": "#d9d9dd", "hover": "#ededf0",
    "text": "#1c1c1f", "muted": "#626269", "line": "#d9d9dd", "track": "#e2e2e6", "field": "#ffffff",
    "button": "#ffffff", "button_hover": "#ededf0", "accent": "#242428", "accent_hover": "#3d3d43",
    "on_accent": "#ffffff", "select": "#d9d9dd", "check": "#4c4c54", "quiet": "#0b7a3e",
    "blocked": "#b3362b", "change": "#8a5a00",
}
DARK = {
    "bg": "#1c1c1e", "side": "#151516", "surface": "#262628", "raised": "#313134", "hover": "#262628",
    "text": "#f2f2f3", "muted": "#a1a1a8", "line": "#343437", "track": "#2c2c2f", "field": "#262628",
    "button": "#2c2c2f", "button_hover": "#3a3a3e", "accent": "#f2f2f3", "accent_hover": "#ffffff",
    "on_accent": "#1c1c1e", "select": "#313134", "check": "#b4b4bb", "quiet": "#62d58c",
    "blocked": "#f58b80", "change": "#f2c75c",
}


def _asset(name: str) -> str | None:
    """A file in assets/, next to the package or inside the packaged .exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(base, "assets", name)
    return path if os.path.exists(path) else None


def icon_path() -> str | None:
    return _asset("icon.ico")


def set_window_icon(win: tk.Misc, ico: str) -> None:
    """Gives the window its own big and small icon (WM_SETICON). The taskbar uses these,
    and Tk only sets a fallback icon that the Windows 11 taskbar ignores."""
    try:
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        win.update_idletasks()
        hwnd = u.GetParent(win.winfo_id())
        for which, metric in ((1, 11), (0, 49)):  # ICON_BIG/SM_CXICON, ICON_SMALL/SM_CXSMICON
            size = u.GetSystemMetrics(metric)
            hicon = u.LoadImageW(None, ico, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if hicon:
                u.SendMessageW(hwnd, 0x80, which, hicon)  # WM_SETICON
    except Exception:
        pass


def windows_dark() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def dark_title_bar(win: tk.Misc, dark: bool) -> None:
    """Asks Windows 10/11 to draw a dark title bar for this window."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), 4) == 0:
                break
    except Exception:
        pass


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def rounded(w: int, h: int, r: float, fill: str, border: str | None = None, line: float = 1.0) -> tk.PhotoImage:
    """A rounded rectangle with smooth edges, as an image with real transparency."""
    f, b = _rgb(fill), _rgb(border or fill)
    r = min(r, w / 2, h / 2)

    def pixel(x: int, y: int) -> bytes:
        dx = max(r - x - 0.5, x + 0.5 - (w - r), 0.0)
        dy = max(r - y - 0.5, y + 0.5 - (h - r), 0.0)
        edge = r - (dx * dx + dy * dy) ** 0.5 if dx and dy else min(x + 0.5, w - x - 0.5, y + 0.5, h - y - 0.5)
        alpha = min(max(edge + 0.5, 0.0), 1.0)
        mix = min(max(edge + 0.5 - line, 0.0), 1.0) if border else 1.0  # 0 = border, 1 = inside
        return bytes([round(b[i] + (f[i] - b[i]) * mix) for i in range(3)] + [round(alpha * 255)])

    raw = b"".join(b"\0" + b"".join(pixel(x, y) for x in range(w)) for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return tk.PhotoImage(data=base64.b64encode(png), format="png")


class Theme:
    def __init__(self, root: tk.Tk):
        self.dark = windows_dark()
        self.p = DARK if self.dark else LIGHT
        self.root = root
        self.scale = max(root.winfo_fpixels("1i") / 96, 1.0)  # 1.25 on a display set to 125%
        self._images: dict[str, tk.PhotoImage] = {}
        self._style()
        self.window(root)
        size = next((n for n in (32, 40, 48, 64) if n >= 32 * self.scale - 1), 64)
        logo = _asset(f"logo-{size}.png")
        self.logo = tk.PhotoImage(file=logo) if logo else None
        ico = icon_path()
        if ico:
            root.iconbitmap(default=ico)  # title bar of every window
            set_window_icon(root, ico)    # taskbar button

    def px(self, n: float) -> int:
        """Pixels for this display scale."""
        return round(n * self.scale)

    def window(self, win: tk.Misc) -> None:
        win.configure(bg=self.p["bg"])
        dark_title_bar(win, self.dark)

    def image(self, name: str, w: float, h: float, r: float, fill: str, border: str | None = None) -> tk.PhotoImage:
        """A rounded box in palette colors. Each one is drawn once."""
        if name not in self._images:
            self._images[name] = rounded(self.px(w), self.px(h), r * self.scale, self.p[fill],
                                         self.p[border] if border else None, self.scale)
        return self._images[name]

    def check(self, kind: str) -> tk.PhotoImage:
        """Check box image: "off", "on" or "part", with some empty space on its right."""
        if "check_" + kind in self._images:
            return self._images["check_" + kind]
        n, p = self.px(18), self.p
        img = rounded(n, n, 5 * self.scale, p["field"] if kind == "off" else p["check"],
                      p["muted"] if kind == "off" else None, self.scale)
        t = max(self.px(1.6), 2)
        if kind == "on":
            x0, y0 = self.px(4.5), self.px(8.5)
            for i in range(self.px(3.2)):
                img.put(p["on_accent"], to=(x0 + i, y0 + i, x0 + i + 1, y0 + i + t))
            x1, y1 = x0 + self.px(3.2) - 1, y0 + self.px(3.2) - 1
            for i in range(self.px(6)):
                img.put(p["on_accent"], to=(x1 + i, y1 - i, x1 + i + 1, y1 - i + t))
        elif kind == "part":
            img.put(p["on_accent"], to=(self.px(5), (n - t) // 2, n - self.px(5), (n - t) // 2 + t))
        out = tk.PhotoImage(width=n + self.px(8), height=n)
        self.root.tk.call(out, "copy", img, "-to", 0, 0)
        self._images["check_" + kind] = out
        return out

    def fold(self, is_open: bool) -> tk.PhotoImage:
        """Arrow of a region: down = open, right = folded."""
        key = f"fold_{is_open}"
        if key not in self._images:
            n, t = self.px(4), max(self.px(1.6), 2)
            img = tk.PhotoImage(width=2 * n + t, height=2 * n + t)
            for i in range(n):
                for k in (i, 2 * n - 1 - i):
                    x, y = (k, n // 2 + i) if is_open else (n // 2 + i, k)
                    img.put(self.p["muted"], to=(x, y, x + (1 if is_open else t), y + (t if is_open else 1)))
            self._images[key] = img
        return self._images[key]

    def _arrow(self) -> tk.PhotoImage:
        """Small down arrow for drop-down fields."""
        n, t = self.px(4), max(self.px(1.6), 2)
        img = tk.PhotoImage(width=2 * n + self.px(12), height=n + t)
        for i in range(n):
            for x in (i, 2 * n - 1 - i):
                img.put(self.p["muted"], to=(x, i, x + 1, i + t))
        self._images["arrow"] = img
        return img

    def _style(self) -> None:
        p, px = self.p, self.px
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            tkfont.nametofont(name).configure(family="Segoe UI", size=10)
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=p["bg"], foreground=p["text"], fieldbackground=p["field"],
                    bordercolor=p["line"], lightcolor=p["bg"], darkcolor=p["bg"], troughcolor=p["bg"],
                    focuscolor=p["accent"], selectbackground=p["select"], selectforeground=p["text"],
                    insertcolor=p["text"], font=("Segoe UI", 10))
        s.configure("TFrame", background=p["bg"])
        s.configure("Dock.TFrame", background=p["side"])
        s.configure("TLabel", background=p["bg"], foreground=p["text"])
        s.configure("Muted.TLabel", foreground=p["muted"])
        s.configure("Heading.TLabel", font=("Segoe UI Semibold", 12))
        s.configure("Step.TLabel", font=("Segoe UI Semibold", 10))
        s.configure("Title.TLabel", font=("Segoe UI Semibold", 18))
        s.configure("Dock.TLabel", background=p["side"], font=("Segoe UI Semibold", 11))
        s.configure("DockMuted.TLabel", background=p["side"], foreground=p["muted"])
        s.configure("Link.TLabel", foreground=p["text"], font=("Segoe UI", 10, "underline"))

        # Buttons and fields: rounded images, stretched in the middle.
        def box(element: str, normal: tuple, *states: tuple) -> None:
            imgs = [(st, self.image(f"{element}{i}", 24, 24, 7, *colors)) for i, (st, colors) in enumerate(states)]
            s.element_create(element, "image", self.image(element, 24, 24, 7, *normal), *imgs,
                             border=px(9), padding=0, sticky="nswe")
        box("GL.button", ("button", "line"), ("disabled", ("bg", "line")), ("active", ("button_hover", "line")),
            ("focus", ("button", "accent")))
        box("GL.accent", ("accent",), ("disabled", ("track",)), ("active", ("accent_hover",)),
            ("focus", ("accent", "text")))
        box("GL.field", ("field", "line"), ("focus", ("field", "accent")))
        for style, element in (("TButton", "GL.button"), ("Accent.TButton", "GL.accent")):
            s.layout(style, [(element, {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        s.configure("TButton", foreground=p["text"], padding=(px(14), px(7)), anchor="center", width=-1)
        s.map("TButton", foreground=[("disabled", p["muted"])])
        s.configure("Accent.TButton", foreground=p["on_accent"], font=("Segoe UI Semibold", 10))
        s.map("Accent.TButton", foreground=[("disabled", p["muted"])])
        s.map("TButton", background=[("active", p["bg"])])
        for style in ("Dock.TButton", "Dock.Accent.TButton"):  # the bottom bar has another background
            s.configure(style, background=p["side"])
            s.map(style, background=[("active", p["side"])])

        s.layout("TEntry", [("GL.field", {"sticky": "nswe", "children": [
            ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
        s.configure("TEntry", foreground=p["text"], background=p["bg"], padding=(px(10), px(7)))
        s.map("TEntry", foreground=[("readonly", p["text"])], background=[("readonly", p["bg"])])

        s.element_create("GL.indicator", "image", self.check("off"), ("selected", self.check("on")))
        s.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("GL.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nswe"})]})])
        s.configure("TCheckbutton", background=p["bg"], foreground=p["text"], padding=(0, px(3)))
        s.map("TCheckbutton", background=[("active", p["bg"])], foreground=[("focus", p["accent"])])

        s.element_create("GL.arrow", "image", self._arrow(), sticky="")
        s.layout("TCombobox", [("GL.field", {"sticky": "nswe", "children": [
            ("GL.arrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
                ("Combobox.textarea", {"sticky": "nswe"})]})]})])
        s.configure("TCombobox", foreground=p["text"], background=p["bg"], padding=(px(10), px(7)))
        s.map("TCombobox", fieldbackground=[("readonly", p["field"])], foreground=[("readonly", p["text"])],
              background=[("readonly", p["bg"])],
              selectbackground=[("readonly", p["field"])], selectforeground=[("readonly", p["text"])])
        for opt, color in (("background", "surface"), ("foreground", "text"),
                           ("selectBackground", "select"), ("selectForeground", "text")):
            self.root.option_add(f"*TCombobox*Listbox.{opt}", p[color])

        s.configure("Treeview", background=p["bg"], fieldbackground=p["bg"], foreground=p["text"],
                    bordercolor=p["bg"], lightcolor=p["bg"], darkcolor=p["bg"], rowheight=px(32),
                    font=("Segoe UI", 10), borderwidth=0)
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])
        s.map("Treeview", background=[("selected", p["select"])], foreground=[("selected", p["text"])])
        s.configure("Treeview.Heading", background=p["bg"], foreground=p["muted"], relief="flat",
                    bordercolor=p["bg"], lightcolor=p["bg"], darkcolor=p["bg"],
                    font=("Segoe UI", 9), padding=(px(4), px(6)))
        s.map("Treeview.Heading", background=[("active", p["bg"])])

        # Thin scroll bar without arrows.
        s.element_create("GL.thumb", "image", self.image("thumb", 10, 24, 5, "raised"),
                         ("disabled", self.image("thumb_off", 10, 24, 5, "bg")),  # everything fits: no bar
                         ("active", self.image("thumb_on", 10, 24, 5, "muted")), border=(0, px(6)), sticky="ns")
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("GL.thumb", {"expand": "1", "sticky": "ns"})]})])
        s.configure("Vertical.TScrollbar", troughcolor=p["bg"], bordercolor=p["bg"], background=p["bg"],
                    lightcolor=p["bg"], darkcolor=p["bg"])
        s.configure("Line.TFrame", background=p["line"])
