#!/usr/bin/env python3
"""CMD-style file explorer for Windows (black / white / Consolas).

Install:  pip install send2trash
Run:      python cmdexplorer.py [start_folder]
"""
import json
import math
import os
import queue
import re
import shutil
import stat
import subprocess
import string
import sys
import threading
import time
import ctypes
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, colorchooser

try:
    from send2trash import send2trash
except ImportError:  # delete-to-Recycle-Bin needs this
    send2trash = None

BG, FG = "#000000", "#c8c8c8"
SEL, SELTXT = "#808080", "#f2f2f2"   # highlighted row / tab: regular gray box, very light text
DEFAULT_FG, DEFAULT_SEL = FG, SEL
FONT_SIZE = 11                 # base text size; Ctrl+wheel changes it
FONT_NAME = None               # chosen in C dialog; None = Consolas (or Courier New)
FONT_CHOICES = ["Consolas", "Cascadia Mono", "Courier New", "Lucida Console", "Century Gothic"]
BASE_SIZE = 11
COLOR_FILE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "cmdexplorer", "colors.json")
NT = os.name == "nt"
INVALID = '<>:"/\\|?*'
DRIVE_TYPES = {2: "Removable", 3: "Local Disk", 4: "Network", 5: "CD-ROM", 6: "RAM Disk"}
_NUM = re.compile(r"(\d+)")


def valid_hex(text):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (text or "").strip())
    return ("#" + m.group(1).lower()) if m else None


def text_on(hexc):
    """Readable text color for a given background: dark on light, light on dark."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return "#101010" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#f2f2f2"


def load_colors():
    global FG, SEL, SELTXT, FONT_SIZE, FONT_NAME
    try:
        with open(COLOR_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        FG = valid_hex(d.get("fg")) or FG
        SEL = valid_hex(d.get("sel")) or SEL
        FONT_SIZE = max(7, min(18, int(d.get("size", FONT_SIZE))))
        if isinstance(d.get("font"), str) and d.get("font") in FONT_CHOICES:
            FONT_NAME = d["font"]
    except Exception:  # noqa: BLE001
        pass
    SELTXT = text_on(SEL)


def save_colors():
    try:
        os.makedirs(os.path.dirname(COLOR_FILE), exist_ok=True)
        with open(COLOR_FILE, "w", encoding="utf-8") as f:
            json.dump({"fg": FG, "sel": SEL, "size": FONT_SIZE, "font": FONT_NAME}, f)
    except Exception:  # noqa: BLE001
        pass


# ----------------------------------------------------------------- helpers
def norm(p):
    return os.path.normcase(os.path.normpath(p)) if p else ""


def natkey(s):
    return [int(x) if i % 2 else x for i, x in enumerate(_NUM.split(s.casefold()))]


def fmt_big(n):
    if n < 1024:
        return f"{n} B"
    for u in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024 or u == "TB":
            return f"{n:,.1f} {u}"


def fmt_size(n):
    return f"{max(1, math.ceil(n / 1024)):,} KB" if n > 0 else "0 KB"


def fmt_time(t, sec=False):
    if t is None:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S" if sec else "%Y-%m-%d %H:%M", time.localtime(t))
    except (OverflowError, OSError, ValueError):
        return ""


def list_drives():
    if not NT:
        return ["/"]
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase) if mask >> i & 1]


def unique_path(dst, is_dir, mode):
    """mode 'copy' -> 'x - Copy', 'x - Copy (2)'; mode 'new' -> 'x (2)', 'x (3)'."""
    if not os.path.exists(dst):
        return dst
    d, n = os.path.split(dst)
    root, ext = (n, "") if is_dir else os.path.splitext(n)
    i = 1
    while True:
        if mode == "copy":
            tag = " - Copy" if i == 1 else f" - Copy ({i})"
        else:
            tag = f" ({i + 1})"
        cand = os.path.join(d, f"{root}{tag}{ext}")
        if not os.path.exists(cand):
            return cand
        i += 1


def copy_any(src, dst):
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)


def _unlock(fn, path, *_):
    os.chmod(path, stat.S_IWRITE)
    fn(path)


def rm_any(p):
    if os.path.isdir(p) and not os.path.islink(p):
        if sys.version_info >= (3, 12):
            shutil.rmtree(p, onexc=_unlock)
        else:
            shutil.rmtree(p, onerror=_unlock)
    else:
        try:
            os.remove(p)
        except PermissionError:
            os.chmod(p, stat.S_IWRITE)
            os.remove(p)


def tree_size(p):
    total = files = dirs = 0
    for dp, dn, fn in os.walk(p, onerror=lambda e: None):
        dirs += len(dn)
        for n in fn:
            files += 1
            try:
                total += os.lstat(os.path.join(dp, n)).st_size
            except OSError:
                pass
    return total, files, dirs


def is_hidden_attrs(attrs, name):
    if NT:
        return bool(attrs & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))
    return name.startswith(".")


class Entry:
    __slots__ = ("name", "disp", "path", "is_dir", "size", "mtime", "hidden", "type", "size_text")

    def __init__(self, path, name=None, de=None, disp=None):
        self.path = path
        self.name = name or os.path.basename(path) or path
        self.disp = disp or self.name
        self.size_text = None
        try:
            st = de.stat() if de is not None else os.stat(path)
        except OSError:
            st = None
        try:
            self.is_dir = de.is_dir() if de is not None else os.path.isdir(path)
        except OSError:
            self.is_dir = False
        self.size = 0 if (st is None or self.is_dir) else st.st_size
        self.mtime = st.st_mtime if st else None
        attrs = getattr(st, "st_file_attributes", 0) if st else 0
        self.hidden = is_hidden_attrs(attrs, self.name)
        if self.is_dir:
            self.type = "<DIR>"
        else:
            ext = os.path.splitext(self.name)[1][1:].upper()
            self.type = f"{ext} File" if ext else "File"


def drive_entry(p):
    e = Entry.__new__(Entry)
    e.path = e.name = e.disp = p
    e.is_dir = True
    e.hidden = False
    e.mtime = None
    e.type = DRIVE_TYPES.get(ctypes.windll.kernel32.GetDriveTypeW(p), "Drive") if NT else "Drive"
    try:
        u = shutil.disk_usage(p)
        e.size = u.total
        e.size_text = f"{fmt_big(u.free)} free of {fmt_big(u.total)}"
    except OSError:
        e.size = 0
        e.size_text = ""
    return e


def load_dir(path):
    if not path:
        return [drive_entry(d) for d in list_drives()]
    out = []
    with os.scandir(path) as it:
        for de in it:
            out.append(Entry(de.path, de.name, de))
    return out


# --------------------------------------------------------------------- tab
class Tab:
    COLS = ("name", "date", "type", "size")
    LABELS = {"name": "Name", "date": "Date modified", "type": "Type", "size": "Size"}

    def __init__(self, app, path):
        self.app = app
        self.path = path
        self.history = [path]
        self.hidx = 0
        self.sort_col = "name"
        self.sort_rev = False
        self.filter = ""
        self.results = None
        self.token = 0
        self.entries = []
        self.view = []
        self.pending = set()
        self.mtime = None
        self.editing = None
        self.ta_buf = ""
        self.ta_time = 0.0
        self.press_iid = ""
        self.press_xy = (0, 0)
        self.collapse = False
        self.dragging = False

        self.frame = tk.Frame(app.nb, bg=BG)
        self.lv = ttk.Treeview(self.frame, columns=self.COLS, show="headings", selectmode="extended")
        vs = ttk.Scrollbar(self.frame, orient="vertical", command=self.lv.yview)
        self.lv.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.lv.pack(side="left", fill="both", expand=True)
        for c, w, a in (("name", 420, "w"), ("date", 170, "w"), ("type", 120, "w"), ("size", 190, "e")):
            self.lv.column(c, width=int(w * FONT_SIZE / BASE_SIZE), anchor=a, stretch=(c == "name"))
            self.lv.heading(c, text=self.LABELS[c], anchor=a, command=lambda c=c: self.sort_by(c))

        lv = self.lv
        lv.bind("<Double-1>", self.on_double)
        lv.bind("<Return>", lambda e: (self.open_entries(self.selected()), "break")[1])
        lv.bind("<BackSpace>", lambda e: (self.step(-1), "break")[1])
        lv.bind("<Button-3>", self.on_rclick)
        lv.bind("<ButtonPress-1>", self.on_press)
        lv.bind("<B1-Motion>", self.on_motion)
        lv.bind("<ButtonRelease-1>", self.on_release)
        lv.bind("<<TreeviewSelect>>", lambda e: self.app.update_status() if self.app.cur is self else None)
        lv.bind("<Key>", self.on_key)
        lv.bind("<Escape>", lambda e: self.clear_filter())

    # ---- data
    def selected(self):
        out = []
        for i in self.lv.selection():
            i = int(i)
            if i < len(self.view):
                out.append(self.view[i])
        return out

    def stamp(self):
        try:
            self.mtime = os.stat(self.path).st_mtime_ns if self.path else None
        except OSError:
            self.mtime = None

    def order(self, items):
        c, rev = self.sort_col, self.sort_rev
        if not self.path:
            return sorted(items, key=lambda e: e.name)

        def key(e):
            if c == "date":
                return (e.mtime or 0, natkey(e.disp))
            if c == "type":
                return (e.type.casefold(), natkey(e.disp))
            if c == "size":
                return (e.size, natkey(e.disp))
            return natkey(e.disp)

        dirs = [e for e in items if e.is_dir]
        files = [e for e in items if not e.is_dir]
        if c in ("size", "type"):
            dirs.sort(key=lambda e: natkey(e.disp))
        else:
            dirs.sort(key=key, reverse=rev)
        files.sort(key=key, reverse=rev)
        return dirs + files

    def update_headings(self):
        for c in self.COLS:
            arrow = (" v" if self.sort_rev else " ^") if c == self.sort_col else ""
            self.lv.heading(c, text=self.LABELS[c] + arrow)

    def sort_by(self, c):
        if c == self.sort_col:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_col, self.sort_rev = c, False
        self.render()

    def render(self, keep=True):
        sel = set(self.pending)
        had_pending = bool(self.pending)
        if keep:
            sel |= {norm(e.path) for e in self.selected()}
        self.pending = set()
        y = self.lv.yview()[0] if keep else 0.0
        items = self.results if self.results is not None else self.entries
        f = self.filter.lower()
        show_h = self.app.show_hidden
        vis = [e for e in items if (show_h or not e.hidden) and (not f or f in e.disp.lower())]
        self.view = self.order(vis)
        kids = self.lv.get_children()
        if kids:
            self.lv.delete(*kids)
        pick = []
        for i, e in enumerate(self.view):
            st = e.size_text if e.size_text is not None else ("" if e.is_dir else fmt_size(e.size))
            self.lv.insert("", "end", iid=str(i), values=(e.disp, fmt_time(e.mtime), e.type, st))
            if norm(e.path) in sel:
                pick.append(str(i))
        if pick:
            self.lv.selection_set(pick)
        if pick and (had_pending or not keep):
            self.lv.see(pick[0])
        elif keep:
            self.lv.yview_moveto(y)
        self.update_headings()
        if self.app.cur is self:
            self.app.update_status()

    # ---- navigation
    def go(self, path, push=True, select=None):
        if path:
            path = os.path.normpath(path)
            if len(path) == 2 and path[1] == ":":
                path += "\\"
        try:
            entries = load_dir(path)
        except OSError as ex:
            self.app.msg(f"ERROR: {ex.strerror or ex}: {path}")
            return False
        if push:
            self.history = self.history[: self.hidx + 1]
            if not self.history or norm(self.history[-1]) != norm(path):
                self.history.append(path)
            self.hidx = len(self.history) - 1
        self.path = path
        self.filter = ""
        self.results = None
        self.token += 1
        self.entries = entries
        self.stamp()
        self.pending = {norm(p) for p in select} if select else set()
        self.render(keep=False)
        self.app.tab_ui(self)
        return True

    def step(self, d):
        i = self.hidx + d
        if 0 <= i < len(self.history) and self.go(self.history[i], push=False):
            self.hidx = i

    def up(self):
        if not self.path:
            return
        parent = os.path.dirname(self.path)
        if norm(parent) == norm(self.path):
            parent = ""
        self.go(parent, select=[self.path])

    def refresh(self):
        if self.editing is not None:
            return
        moved = False
        if self.path:
            p = self.path
            while p and not os.path.isdir(p):
                n = os.path.dirname(p)
                if n == p:
                    p = ""
                    break
                p = n
            if norm(p) != norm(self.path):
                self.path, moved = p, True
        try:
            self.entries = load_dir(self.path)
        except OSError:
            return
        if self.results is not None:
            self.results = [e for e in self.results if os.path.exists(e.path)]
        self.stamp()
        self.render(keep=True)
        if moved:
            self.app.tab_ui(self)

    def set_filter(self, text):
        self.filter = text
        self.render()

    def clear_filter(self):
        self.filter = ""
        self.results = None
        self.token += 1
        self.app.set_search_text("")
        self.render()
        return "break"

    def open_entries(self, ents):
        if not ents:
            return
        dirs = [e for e in ents if e.is_dir]
        files = [e for e in ents if not e.is_dir]
        if len(ents) == 1 and dirs:
            self.go(dirs[0].path)
            return
        for e in files:
            self.app.open_path(e.path)
        for e in dirs:
            self.app.new_tab(e.path, switch=False)

    # ---- events
    def on_double(self, ev):
        if self.lv.identify_region(ev.x, ev.y) != "cell":
            return None
        iid = self.lv.identify_row(ev.y)
        if iid and int(iid) < len(self.view):
            self.open_entries([self.view[int(iid)]])
        return "break"

    def on_rclick(self, ev):
        iid = self.lv.identify_row(ev.y)
        if iid:
            if iid not in self.lv.selection():
                self.lv.selection_set(iid)
        else:
            sel = self.lv.selection()
            if sel:
                self.lv.selection_remove(*sel)
        self.lv.focus_set()
        self.app.popup(self, ev)

    def on_key(self, ev):
        ch = ev.char
        if not ch or not ch.isprintable() or ev.state & 0x4 or ev.state & 0x20000:
            return None
        now = time.time()
        if now - self.ta_time > 1.0:
            self.ta_buf = ""
        if ch == " " and not self.ta_buf:
            return None
        self.ta_buf += ch.lower()
        self.ta_time = now
        for i, e in enumerate(self.view):
            if e.disp.lower().startswith(self.ta_buf):
                self.lv.selection_set(str(i))
                self.lv.focus(str(i))
                self.lv.see(str(i))
                return "break"
        return None

    def on_press(self, ev):
        self.lv.focus_set()
        self.dragging = False
        iid = self.lv.identify_row(ev.y)
        if self.lv.identify_region(ev.x, ev.y) != "cell":
            iid = ""
        self.press_iid = iid
        self.press_xy = (ev.x, ev.y)
        self.collapse = False
        if iid and iid in self.lv.selection() and not (ev.state & 0x5):
            self.collapse = len(self.lv.selection()) > 1
            return "break"
        return None

    def on_motion(self, ev):
        if not self.press_iid or not self.path:
            return None
        if not self.dragging:
            if abs(ev.x - self.press_xy[0]) + abs(ev.y - self.press_xy[1]) < 8:
                return None
            self.dragging = True
        self.lv.configure(cursor="plus" if ev.state & 0x4 else "fleur")
        return "break"

    def on_release(self, ev):
        was = self.dragging
        self.dragging = False
        self.lv.configure(cursor="")
        if was:
            self.app.drop_on(self.selected(), ev.x_root, ev.y_root, bool(ev.state & 0x4))
            return "break"
        if self.collapse and self.press_iid:
            self.lv.selection_set(self.press_iid)
            self.collapse = False
        return None

    # ---- inline rename
    def rename_start(self):
        sel = self.lv.selection()
        if len(sel) != 1 or not self.path or self.editing is not None:
            return
        iid = sel[0]
        self.lv.see(iid)
        self.lv.update_idletasks()
        bb = self.lv.bbox(iid, "name")
        if not bb:
            return
        e = self.view[int(iid)]
        x, y, w, h = bb
        ent = tk.Entry(self.lv, bg=BG, fg=FG, insertbackground=FG, insertwidth=2, relief="flat",
                       highlightthickness=1, highlightbackground=BG, highlightcolor=BG,
                       selectbackground=SEL, selectforeground=SELTXT, font=self.app.font)
        ent.insert(0, e.name)
        dot = e.name.rfind(".")
        end = len(e.name) if (e.is_dir or dot <= 0) else dot
        ent.selection_range(0, end)
        ent.icursor(end)
        ent.place(x=x, y=y, width=w, height=h)
        ent.focus_set()
        self.editing = ent
        done = {"v": False}

        def commit(_ev=None):
            if done["v"]:
                return
            done["v"] = True
            new = ent.get().strip()
            ent.destroy()
            self.editing = None
            self.lv.focus_set()
            if new and new != e.name:
                self.app.do_rename(e, new)

        def cancel(_ev=None):
            if not done["v"]:
                done["v"] = True
                ent.destroy()
                self.editing = None
                self.lv.focus_set()
            return "break"

        ent.bind("<Return>", commit)
        ent.bind("<Escape>", cancel)
        ent.bind("<FocusOut>", commit)


# --------------------------------------------------------------------- app
class App(tk.Tk):
    def __init__(self, start):
        super().__init__()
        self.title("EXPLORER")
        self.geometry("1180x700")
        self.minsize(640, 360)
        self.configure(bg=BG)
        fams = set(tkfont.families())
        default = "Consolas" if (NT or "Consolas" in fams) else "Courier New"
        self.font = tkfont.Font(family=FONT_NAME or default, size=FONT_SIZE)
        self.option_add("*Font", self.font)
        self.show_hidden = False
        self.clip = None
        self.undo = []
        self.tabs = []
        self.fmap = {}
        self.cur = None
        self.busy = 0
        self.q = queue.Queue()
        self._mid = None
        self._lock = False
        self.tpath = {}
        self.unloaded = set()

        self.style_all()
        self.build(start)
        self.keys()
        self.after(300, self.dark_titlebar)
        self.after(100, self.pump)
        self.after(1500, self.poll)

    # ---- text size (Ctrl+wheel)
    def zoom(self, step):
        global FONT_SIZE
        new = max(7, min(18, FONT_SIZE + step))
        if new == FONT_SIZE:
            return "break"
        FONT_SIZE = new
        self.font.configure(size=new)
        self.style_all()
        self.apply_widths()
        save_colors()
        self.msg(f"text size {new}")
        return "break"

    def apply_widths(self):
        f = FONT_SIZE / BASE_SIZE
        for t in self.tabs:
            for c, w in (("name", 420), ("date", 170), ("type", 120), ("size", 190)):
                t.lv.column(c, width=int(w * f))
        self.tv.column("#0", width=int(260 * f))

    # ---- colors
    def set_colors(self, fg, sel):
        global FG, SEL, SELTXT
        old_fg, old_sel, old_txt = FG, SEL, SELTXT
        new_txt = text_on(sel)
        pairs = (("fg", old_fg, fg), ("insertbackground", old_fg, fg),
                 ("selectbackground", old_sel, sel), ("activebackground", old_sel, sel),
                 ("selectforeground", old_txt, new_txt), ("activeforeground", old_txt, new_txt))
        stack = [self]
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            for opt, was, now in pairs:
                try:
                    if str(w.cget(opt)).lower() == was.lower():
                        w.configure(**{opt: now})
                except tk.TclError:
                    pass
        FG, SEL, SELTXT = fg, sel, new_txt
        self.style_all()
        save_colors()
        self.msg(f"colors set: font {fg}, highlight {sel}")

    def set_font(self, name):
        global FONT_NAME
        FONT_NAME = name
        self.font.configure(family=name)
        self.style_all()
        save_colors()

    def open_colors(self):
        top = tk.Toplevel(self)
        top.title("COLORS AND FONT")
        top.configure(bg=BG)
        top.transient(self)
        top.resizable(False, False)
        top.option_add("*TCombobox*Listbox.background", BG)
        top.option_add("*TCombobox*Listbox.foreground", FG)
        top.option_add("*TCombobox*Listbox.selectBackground", SEL)
        top.option_add("*TCombobox*Listbox.selectForeground", SELTXT)
        v_fg = tk.StringVar(value=FG)
        v_sel = tk.StringVar(value=SEL)
        cur_font = self.font.actual("family")
        fams = set(tkfont.families())
        choices = [f for f in FONT_CHOICES if f in fams or f == cur_font]
        v_font = tk.StringVar(value=cur_font)
        status = tk.Label(top, text="", bg=BG, fg=FG, font=self.font, anchor="w")

        def pick(var):
            res = colorchooser.askcolor(color=var.get(), parent=top, title="Pick color")
            if res and res[1]:
                var.set(res[1])

        def row(r, label, var):
            tk.Label(top, text=label, bg=BG, fg=FG, font=self.font).grid(row=r, column=0, sticky="w", padx=12, pady=6)
            e = self.mk_entry(top, textvariable=var, width=10)
            e.grid(row=r, column=1, padx=4, pady=6, sticky="we")
            self.mk_btn(top, "...", lambda: pick(var)).grid(row=r, column=2, padx=(4, 12), pady=6)
            return e

        tk.Label(top, text="font", bg=BG, fg=FG, font=self.font).grid(row=0, column=0, sticky="w", padx=12, pady=6)
        cb = ttk.Combobox(top, values=choices, textvariable=v_font, state="readonly", width=18,
                          font=self.font)
        cb.grid(row=0, column=1, columnspan=2, padx=(4, 12), pady=6, sticky="we")
        first = row(1, "font color", v_fg)
        row(2, "highlight color", v_sel)
        prev_fg = tk.Label(top, text="Normal text", font=self.font)
        prev_sel = tk.Label(top, text="Highlighted row", font=self.font)
        prev_fg.grid(row=3, column=0, columnspan=3, sticky="we", padx=12, pady=(10, 4))
        prev_sel.grid(row=4, column=0, columnspan=3, sticky="we", padx=12, pady=4)
        status.grid(row=5, column=0, columnspan=3, sticky="we", padx=12)

        def preview(*_):
            f, s_ = valid_hex(v_fg.get()), valid_hex(v_sel.get())
            if f is None or s_ is None:
                status.config(text="use 6 hex digits, e.g. #c8c8c8")
                return
            status.config(text="")
            prev_fg.config(bg=BG, fg=f)
            prev_sel.config(bg=s_, fg=text_on(s_))

        def apply(_e=None):
            f, s_ = valid_hex(v_fg.get()), valid_hex(v_sel.get())
            if f is None or s_ is None:
                preview()
            else:
                if v_font.get() != self.font.actual("family"):
                    self.set_font(v_font.get())
                self.set_colors(f, s_)
            return "break"

        def reset():
            v_fg.set(DEFAULT_FG)
            v_sel.set(DEFAULT_SEL)
            v_font.set("Consolas" if "Consolas" in choices else choices[0])

        v_fg.trace_add("write", preview)
        v_sel.trace_add("write", preview)
        preview()
        btns = tk.Frame(top, bg=BG)
        btns.grid(row=6, column=0, columnspan=3, pady=(8, 12))
        for txt, fn in (("apply", apply), ("reset", reset), ("close", top.destroy)):
            tk.Button(btns, text=txt, command=fn, bg=BG, fg=FG, activebackground=SEL,
                      activeforeground=SELTXT, relief="flat", bd=0, highlightthickness=1,
                      highlightbackground=BG, highlightcolor=BG, font=self.font,
                      takefocus=0, padx=8).pack(side="left", padx=4)
        top.bind("<Return>", apply)
        top.bind("<Escape>", lambda e: top.destroy())
        first.focus_set()

    # ---- native title bar (Windows 11)
    def dark_titlebar(self):
        if not NT:
            return
        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())

            def dwm(attr, colorref):
                v = ctypes.c_int(colorref)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
            dwm(20, 1)           # immersive dark mode
            dwm(35, 0x000000)    # caption color: black
            dwm(36, 0x00AAAAAA)  # caption text: gray, same as the browser
            dwm(34, 0x000000)    # window border: black
        except Exception:  # noqa: BLE001
            pass

    # ---- styling
    def style_all(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=BG, background=BG, foreground=FG, arrowcolor=FG,
                     bordercolor=BG, lightcolor=BG, darkcolor=BG, selectbackground=BG, selectforeground=FG)
        st.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)],
               selectbackground=[("readonly", BG)], selectforeground=[("readonly", FG)])
        st.configure(".", background=BG, foreground=FG, fieldbackground=BG, font=self.font,
                     bordercolor=BG, lightcolor=BG, darkcolor=BG, troughcolor=BG, focuscolor=BG)
        st.configure("Treeview", background=BG, fieldbackground=BG, foreground=FG, borderwidth=0,
                     rowheight=self.font.metrics("linespace") + 4, font=self.font)
        st.map("Treeview", background=[("selected", SEL)], foreground=[("selected", SELTXT)])
        st.configure("Treeview.Heading", background=BG, foreground=FG, relief="flat", borderwidth=0,
                     bordercolor=BG, lightcolor=BG, darkcolor=BG, font=self.font)
        st.map("Treeview.Heading", background=[("active", SEL)], foreground=[("active", SELTXT)])
        for o in ("Vertical", "Horizontal"):
            st.configure(f"{o}.TScrollbar", background=BG, troughcolor=BG, bordercolor=FG,
                         arrowcolor=FG, lightcolor=FG, darkcolor=FG, gripcount=0, relief="flat")
            st.map(f"{o}.TScrollbar", background=[("active", SEL)], arrowcolor=[("active", SELTXT)])
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 2, 0, 0))
        st.configure("TNotebook.Tab", background=BG, foreground=FG, padding=(8, 2), borderwidth=0,
                     bordercolor=BG, lightcolor=BG, darkcolor=BG)
        st.map("TNotebook.Tab", background=[("selected", SEL)], foreground=[("selected", SELTXT)])
        st.layout("TNotebook.Tab", [("Notebook.tab", {"sticky": "nswe", "children": [
            ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                ("Notebook.label", {"side": "top", "sticky": ""})]})]})])

    def mk_entry(self, parent, **kw):
        return tk.Entry(parent, bg=BG, fg=FG, insertbackground=FG, insertwidth=2, relief="flat",
                        highlightthickness=1, highlightbackground=BG, highlightcolor=BG,
                        selectbackground=SEL, selectforeground=SELTXT, font=self.font, **kw)

    def mk_btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg=BG, fg=FG, activebackground=SEL,
                         activeforeground=SELTXT, relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=BG, highlightcolor=BG, font=self.font, width=3, takefocus=0)

    # ---- layout
    def build(self, start):
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=4, pady=(4, 2))
        for txt, cmd in (("<", lambda: self.cur.step(-1)), (">", lambda: self.cur.step(1)),
                         ("^", lambda: self.cur.up()), ("R", lambda: self.cur.refresh()),
                         ("H", self.toggle_hidden), ("+", lambda: self.new_tab(self.cur.path)),
                         ("C", self.open_colors)):
            self.mk_btn(top, txt, cmd).pack(side="left", padx=(0, 3))
        tk.Label(top, text=">", bg=BG, fg=FG, font=self.font).pack(side="left", padx=(6, 3))
        self.sv = tk.StringVar()
        self.sv.trace_add("write", self.on_search_change)
        self.search = self.mk_entry(top, textvariable=self.sv, width=24)
        self.search.pack(side="right", padx=(6, 0))
        tk.Label(top, text="find:", bg=BG, fg=FG, font=self.font).pack(side="right", padx=(8, 3))
        self.addr = self.mk_entry(top)
        self.addr.pack(side="left", fill="x", expand=True)
        self.addr.bind("<Return>", self.addr_go)
        self.addr.bind("<FocusIn>", lambda e: self.addr.after(1, lambda: self.addr.selection_range(0, "end")))
        self.addr.bind("<FocusOut>", lambda e: self.show_addr())
        self.addr.bind("<Escape>", lambda e: (self.show_addr(), self.cur.lv.focus_set(), "break")[2])
        self.search.bind("<Return>", lambda e: self.deep_search())
        self.search.bind("<Escape>", lambda e: (self.cur.clear_filter(), self.cur.lv.focus_set(), "break")[2])

        tk.Frame(self, bg=BG, height=1).pack(fill="x")

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(side="bottom", fill="x")
        tk.Frame(bottom, bg=BG, height=1).pack(fill="x")
        self.llbl = tk.Label(bottom, text="", bg=BG, fg=FG, anchor="w", font=self.font)
        self.llbl.pack(side="left", padx=6)
        self.rlbl = tk.Label(bottom, text="", bg=BG, fg=FG, anchor="e", font=self.font)
        self.rlbl.pack(side="right", padx=6)

        pw = tk.PanedWindow(self, orient="horizontal", bg=BG, sashwidth=2, bd=0, sashrelief="flat")
        pw.pack(fill="both", expand=True)
        left = tk.Frame(pw, bg=BG)
        self.tv = ttk.Treeview(left, show="tree", selectmode="browse")
        tvs = ttk.Scrollbar(left, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=tvs.set)
        tvs.pack(side="right", fill="y")
        self.tv.pack(side="left", fill="both", expand=True)
        self.tv.column("#0", width=int(260 * FONT_SIZE / BASE_SIZE), stretch=True)
        self.tv.bind("<<TreeviewOpen>>", self.on_tree_open)
        self.tv.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.nb = ttk.Notebook(pw)
        self.nb.enable_traversal()
        self.nb.bind("<<NotebookTabChanged>>", self.on_tab_changed)
        self.nb.bind("<Button-2>", self.on_tab_middle)
        pw.add(left, width=260, minsize=120)
        pw.add(self.nb, minsize=300, stretch="always")

        self.build_tree()
        self.new_tab(start or os.path.expanduser("~"))

    # ---- folder tree
    def tree_add(self, parent, text, path):
        iid = self.tv.insert(parent, "end", text=text)
        self.tpath[iid] = path
        self.tv.insert(iid, "end", text="")
        self.unloaded.add(iid)
        return iid

    def build_tree(self):
        home = os.path.expanduser("~")
        self.tree_add("", os.path.basename(home) or home, home)
        for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
            p = os.path.join(home, n)
            if os.path.isdir(p):
                self.tree_add("", n, p)
        self.thispc = self.tree_add("", "This PC", "")
        self.tree_expand(self.thispc)
        self.tv.item(self.thispc, open=True)

    def tree_expand(self, iid):
        if iid not in self.unloaded:
            return
        self.unloaded.discard(iid)
        for k in self.tv.get_children(iid):
            self.tv.delete(k)
        path = self.tpath.get(iid)
        if path == "":
            for d in list_drives():
                self.tree_add(iid, d, d)
            return
        subs = []
        try:
            with os.scandir(path) as it:
                for de in it:
                    try:
                        if not de.is_dir():
                            continue
                        attrs = getattr(de.stat(), "st_file_attributes", 0)
                        if self.show_hidden or not is_hidden_attrs(attrs, de.name):
                            subs.append((de.name, de.path))
                    except OSError:
                        pass
        except OSError:
            return
        for n, p in sorted(subs, key=lambda x: natkey(x[0])):
            self.tree_add(iid, n, p)

    def _is_open(self, iid):
        return self.tv.item(iid, "open") in (1, True, "1", "true", "True")

    def on_tree_open(self, _ev=None):
        for iid in [i for i in self.unloaded if self._is_open(i)]:
            self.tree_expand(iid)

    def on_tree_select(self, _ev=None):
        sel = self.tv.selection()
        if not sel or not self.cur:
            return
        p = self.tpath.get(sel[0])
        if p is None or norm(p) == norm(self.cur.path):
            return
        self.cur.go(p)

    def tree_reveal(self, path):
        if not path:
            self.tv.selection_set(self.thispc)
            return
        drive, rest = os.path.splitdrive(os.path.normpath(path))
        parts = [drive + "\\"] + [c for c in rest.strip("\\/").split("\\") if c]
        node = self.thispc
        self.tree_expand(node)
        self.tv.item(node, open=True)
        cur = ""
        found = False
        for i, part in enumerate(parts):
            cur = part if i == 0 else os.path.join(cur, part)
            nxt = None
            for ch in self.tv.get_children(node):
                if norm(self.tpath.get(ch, "")) == norm(cur):
                    nxt = ch
                    break
            if nxt is None:
                break
            node, found = nxt, True
            if i < len(parts) - 1:
                self.tree_expand(node)
                self.tv.item(node, open=True)
        if found:
            self.tv.selection_set(node)
            self.tv.see(node)

    # ---- tabs
    def tab_title(self, t):
        n = os.path.basename(t.path.rstrip("\\/")) or t.path or "This PC"
        return " " + (n if len(n) <= 20 else n[:19] + "~") + " "

    def new_tab(self, path=None, switch=True):
        if path is None:
            path = self.cur.path if self.cur else os.path.expanduser("~")
        t = Tab(self, path)
        self.tabs.append(t)
        self.fmap[str(t.frame)] = t
        self.nb.add(t.frame, text=self.tab_title(t))
        if switch:
            self.cur = t
            self.nb.select(t.frame)
        if not t.go(path, push=False):
            t.go("", push=False)
        if switch:
            t.lv.focus_set()
        return t

    def close_tab(self, t=None):
        t = t or self.cur
        if len(self.tabs) == 1:
            self.destroy()
            return
        i = self.tabs.index(t)
        was_cur = self.cur is t
        self.nb.forget(t.frame)
        self.tabs.remove(t)
        self.fmap.pop(str(t.frame), None)
        t.frame.destroy()
        if was_cur:
            self.cur = None
            new = self.tabs[min(i, len(self.tabs) - 1)]
            self.nb.select(new.frame)
            self.set_current(new)

    def set_current(self, t):
        self.cur = t
        t.refresh()
        self.tab_ui(t)
        self.update_status()
        t.lv.focus_set()

    def on_tab_changed(self, _ev=None):
        try:
            t = self.fmap.get(str(self.nb.select()))
        except tk.TclError:
            return
        if t is not None and t is not self.cur:
            self.set_current(t)

    def on_tab_middle(self, ev):
        try:
            i = self.nb.index(f"@{ev.x},{ev.y}")
        except tk.TclError:
            return
        if 0 <= i < len(self.tabs):
            self.close_tab(self.fmap.get(str(self.nb.tabs()[i])))

    def tab_ui(self, t):
        try:
            self.nb.tab(t.frame, text=self.tab_title(t))
        except tk.TclError:
            return
        if t is self.cur:
            self.show_addr()
            self.title((t.path or "This PC") + ">")
            self.set_search_text(t.filter)
            self.tree_reveal(t.path)
            self.update_status()

    # ---- top bar
    def show_addr(self):
        if self.cur:
            self.addr.delete(0, "end")
            self.addr.insert(0, self.cur.path or "This PC")

    def addr_go(self, _ev=None):
        t = self.cur
        txt = os.path.expandvars(os.path.expanduser(self.addr.get().strip().strip('"')))
        if txt.lower() in ("", "this pc", "pc"):
            t.go("")
        else:
            if len(txt) == 2 and txt[1] == ":":
                txt += "\\"
            if not os.path.isabs(txt):
                txt = os.path.join(t.path, txt)
            if os.path.isdir(txt):
                t.go(txt)
            elif os.path.isfile(txt):
                self.open_path(txt)
            else:
                self.msg("path not found: " + txt)
        t.lv.focus_set()

    def set_search_text(self, text):
        self._lock = True
        try:
            self.sv.set(text)
        finally:
            self._lock = False

    def on_search_change(self, *_):
        if self._lock or not self.cur:
            return
        self.cur.set_filter(self.sv.get())

    def deep_search(self):
        t = self.cur
        text = self.sv.get().strip().lower()
        if not text:
            return
        if not t.path:
            self.msg("open a folder first")
            return
        t.token += 1
        token, root = t.token, t.path

        def job():
            out = []
            for dp, dn, fn in os.walk(root, onerror=lambda e: None):
                if t.token != token:
                    return None
                for n in dn + fn:
                    if text in n.lower():
                        p = os.path.join(dp, n)
                        out.append(Entry(p, n, None, disp=os.path.relpath(p, root)))
                        if len(out) >= 5000:
                            return out
            return out

        def done(res, err):
            if res is None or t.token != token or t not in self.tabs:
                return
            t.results = res
            t.render(keep=False)
            self.msg(f"search: {len(res)} match(es)" + (" (limit)" if len(res) >= 5000 else ""))

        self.run_bg(job, done, "Searching")

    # ---- status / messages
    def msg(self, text, ms=5000):
        self.rlbl.config(text=text)
        if self._mid:
            self.after_cancel(self._mid)
        self._mid = self.after(ms, lambda: self.rlbl.config(text=""))

    def update_status(self):
        t = self.cur
        if not t:
            return
        parts = [f"{len(t.view)} items"]
        sel = t.selected()
        if sel:
            parts.append(f"{len(sel)} selected")
            files = [e for e in sel if not e.is_dir]
            if files:
                parts.append(fmt_big(sum(e.size for e in files)))
        if t.results is not None:
            parts.append("search")
        if self.show_hidden:
            parts.append("hidden:on")
        self.llbl.config(text=" | ".join(parts))

    def toggle_hidden(self):
        self.show_hidden = not self.show_hidden
        for t in self.tabs:
            t.render()
        self.msg("hidden files: " + ("shown" if self.show_hidden else "hidden"))

    # ---- background work
    def run_bg(self, fn, done=None, label="Working"):
        self.busy += 1
        self.msg(label + " ...", 600000)

        def work():
            try:
                r = (fn(), None)
            except Exception as ex:  # noqa: BLE001
                r = (None, ex)
            self.q.put((done, r[0], r[1]))

        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                done, res, err = self.q.get_nowait()
                self.busy -= 1
                if self.busy <= 0:
                    self.msg("")
                if err is not None:
                    self.msg("ERROR: " + str(err))
                    messagebox.showerror("Error", str(err))
                if done:
                    done(res, err)
        except queue.Empty:
            pass
        self.after(100, self.pump)

    def poll(self):
        t = self.cur
        try:
            if t and t.path and t.results is None and t.editing is None and not t.dragging:
                if os.stat(t.path).st_mtime_ns != t.mtime:
                    t.refresh()
        except OSError:
            if t:
                t.refresh()
        self.after(1500, self.poll)

    def refresh_all(self):
        for t in self.tabs:
            t.refresh()

    # ---- file operations
    def open_path(self, p):
        try:
            if hasattr(os, "startfile"):
                os.startfile(p)
            else:
                subprocess.Popen(["xdg-open", p])
        except OSError as ex:
            self.msg(f"ERROR: {ex}")

    def open_cmd(self, path):
        if not path:
            return
        try:
            subprocess.Popen(["cmd.exe"], cwd=path, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except OSError as ex:
            self.msg(f"ERROR: {ex}")

    def set_clip(self, mode):
        t = self.cur
        ents = t.selected()
        if not t.path or not ents:
            return
        self.clip = {"mode": mode, "paths": [e.path for e in ents]}
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(self.clip["paths"]))
        except tk.TclError:
            pass
        self.msg(f"{mode}: {len(ents)} item(s)")

    def paste(self):
        if self.clip and self.cur.path:
            self.transfer(list(self.clip["paths"]), self.cur.path, self.clip["mode"])

    def transfer(self, paths, dest, mode):
        if not dest or not paths:
            return

        def job():
            pairs, errs = [], []
            for src in paths:
                try:
                    isd = os.path.isdir(src)
                    name = os.path.basename(src.rstrip("\\/"))
                    dst = os.path.join(dest, name)
                    if isd and (norm(dest) == norm(src) or norm(dest).startswith(norm(src).rstrip(os.sep) + os.sep)):
                        raise OSError("cannot place a folder inside itself")
                    if mode == "cut":
                        if norm(os.path.dirname(src)) == norm(dest):
                            continue
                        if os.path.exists(dst):
                            dst = unique_path(dst, isd, "copy")
                        shutil.move(src, dst)
                    else:
                        if os.path.exists(dst):
                            dst = unique_path(dst, isd, "copy")
                        copy_any(src, dst)
                    pairs.append((src, dst))
                except Exception as ex:  # noqa: BLE001
                    errs.append(f"{os.path.basename(src)}: {ex}")
            return pairs, errs

        def done(res, err):
            if res is None:
                return
            pairs, errs = res
            if pairs:
                self.undo.append(("move" if mode == "cut" else "copy", pairs))
            if mode == "cut" and self.clip and self.clip["mode"] == "cut":
                self.clip = None
            for t in self.tabs:
                t.pending |= {norm(d) for _, d in pairs}
            self.refresh_all()
            self.msg(f"{'moved' if mode == 'cut' else 'copied'}: {len(pairs)} item(s)")
            if errs:
                messagebox.showerror("Errors", "\n".join(errs[:8]))

        self.run_bg(job, done, "Copying" if mode == "copy" else "Moving")

    def delete(self, permanent=False):
        t = self.cur
        ents = t.selected()
        if not t.path or not ents:
            return
        paths = [os.path.abspath(e.path) for e in ents]
        if permanent:
            if not messagebox.askyesno("Delete permanently",
                                       f"Permanently delete {len(paths)} item(s)?\nThis cannot be undone.",
                                       icon="warning"):
                return
        elif send2trash is None:
            messagebox.showerror("Missing module", "Recycle Bin delete needs:  pip install send2trash")
            return

        def job():
            errs = []
            for p in paths:
                try:
                    rm_any(p) if permanent else send2trash(p)
                except Exception as ex:  # noqa: BLE001
                    errs.append(f"{os.path.basename(p)}: {ex}")
            return errs

        def done(errs, err):
            self.refresh_all()
            if errs is not None:
                self.msg(f"deleted: {len(paths) - len(errs)} item(s)")
                if errs:
                    messagebox.showerror("Errors", "\n".join(errs[:8]))

        self.run_bg(job, done, "Deleting")

    def rename(self):
        self.cur.rename_start()

    def do_rename(self, e, new):
        bad = any(c in new for c in INVALID) or new.endswith((" ", ".")) or new in (".", "..")
        if bad:
            messagebox.showerror("Rename", 'Invalid name. A name cannot contain  < > : " / \\ | ? *')
            return
        dst = os.path.join(os.path.dirname(e.path), new)
        if os.path.exists(dst) and norm(dst) != norm(e.path):
            messagebox.showerror("Rename", "Name already exists: " + new)
            return
        try:
            os.rename(e.path, dst)
        except OSError as ex:
            messagebox.showerror("Rename", str(ex))
            return
        self.undo.append(("rename", (dst, e.path)))
        for t in self.tabs:
            t.pending.add(norm(dst))
        self.refresh_all()

    def new_item(self, kind):
        t = self.cur
        if not t.path:
            return
        if t.filter or t.results is not None:
            t.clear_filter()
        isd = kind == "dir"
        p = unique_path(os.path.join(t.path, "New folder" if isd else "New Text Document.txt"), isd, "new")
        try:
            if isd:
                os.mkdir(p)
            else:
                open(p, "x").close()
        except OSError as ex:
            self.msg(f"ERROR: {ex}")
            return
        self.undo.append(("new", [p]))
        t.pending = {norm(p)}
        t.refresh()
        t.lv.focus_set()
        self.after(60, t.rename_start)

    def undo_last(self):
        if not self.undo:
            self.msg("nothing to undo")
            return
        kind, data = self.undo.pop()

        def trash(p):
            p = os.path.abspath(p)
            if send2trash is not None:
                send2trash(p)
            else:
                rm_any(p)

        def job():
            errs = []
            if kind == "rename":
                cur, old = data
                try:
                    os.rename(cur, old)
                except OSError as ex:
                    errs.append(str(ex))
            elif kind == "move":
                for src, dst in reversed(data):
                    try:
                        tgt = src
                        if os.path.exists(tgt):
                            tgt = unique_path(src, os.path.isdir(dst), "copy")
                        shutil.move(dst, tgt)
                    except Exception as ex:  # noqa: BLE001
                        errs.append(str(ex))
            else:
                for p in ([d for _, d in data] if kind == "copy" else data):
                    try:
                        trash(p)
                    except Exception as ex:  # noqa: BLE001
                        errs.append(str(ex))
            return errs

        def done(errs, err):
            self.refresh_all()
            if errs is not None:
                self.msg(f"undo {kind}: done" if not errs else f"undo {kind}: {len(errs)} error(s)")
                if errs:
                    messagebox.showerror("Undo", "\n".join(errs[:8]))

        self.run_bg(job, done, "Undoing")

    def select_all(self):
        lv = self.cur.lv
        kids = lv.get_children()
        if kids:
            lv.selection_set(kids)

    def copy_path(self):
        t = self.cur
        ents = t.selected()
        paths = [e.path for e in ents] if ents else ([t.path] if t.path else [])
        if paths:
            self.clipboard_clear()
            self.clipboard_append("\n".join(paths))
            self.msg("path copied")

    # ---- drag and drop (internal)
    def drop_target(self, xr, yr):
        w = self.winfo_containing(xr, yr)
        if w is None:
            return None
        for t in self.tabs:
            if w is t.lv:
                iid = w.identify_row(yr - w.winfo_rooty())
                if iid and int(iid) < len(t.view):
                    e = t.view[int(iid)]
                    if e.is_dir:
                        return e.path
                return t.path or None
            if str(w).startswith(str(t.frame)):
                return t.path or None
        if w is self.tv:
            iid = w.identify_row(yr - w.winfo_rooty())
            return self.tpath.get(iid) or None
        if w is self.nb:
            try:
                i = self.nb.index(f"@{xr - w.winfo_rootx()},{yr - w.winfo_rooty()}")
                return self.tabs[i].path or None
            except (tk.TclError, IndexError):
                return None
        return None

    def drop_on(self, ents, xr, yr, ctrl):
        if not self.cur.path or not ents:
            return
        dest = self.drop_target(xr, yr)
        if not dest:
            return
        paths = [e.path for e in ents if norm(e.path) != norm(dest)]
        if not paths:
            return
        same = os.path.splitdrive(paths[0])[0].lower() == os.path.splitdrive(dest)[0].lower()
        self.transfer(paths, dest, "copy" if (ctrl or not same) else "cut")

    # ---- context menu
    def popup(self, t, ev):
        ents = t.selected()
        m = tk.Menu(self, tearoff=0, bg=BG, fg=FG, activebackground=SEL, activeforeground=SELTXT,
                    bd=0, relief="flat", font=self.font)

        def add(label, cmd, acc=None):
            m.add_command(label=label, command=cmd, accelerator=acc)

        if ents:
            add("Open", lambda: t.open_entries(ents), "Enter")
            if len(ents) == 1 and ents[0].is_dir:
                add("Open in new tab", lambda: self.new_tab(ents[0].path))
                if t.path:
                    add("Open cmd here", lambda: self.open_cmd(ents[0].path))
            if t.path:
                m.add_separator()
                add("Cut", lambda: self.set_clip("cut"), "Ctrl+X")
                add("Copy", lambda: self.set_clip("copy"), "Ctrl+C")
                add("Copy path", self.copy_path, "Ctrl+Shift+C")
                if self.clip and ents[0].is_dir and len(ents) == 1:
                    add("Paste into", lambda: self.transfer(list(self.clip["paths"]), ents[0].path,
                                                           self.clip["mode"]))
                m.add_separator()
                if len(ents) == 1:
                    add("Rename", self.rename, "F2")
                add("Delete", self.delete, "Del")
                add("Delete permanently", lambda: self.delete(True), "Shift+Del")
            m.add_separator()
            add("Properties", lambda: self.properties(ents), "Alt+Enter")
        else:
            if t.path:
                add("New folder", lambda: self.new_item("dir"), "Ctrl+Shift+N")
                add("New file", lambda: self.new_item("file"))
                if self.clip:
                    add("Paste", self.paste, "Ctrl+V")
                m.add_separator()
                add("Open cmd here", lambda: self.open_cmd(t.path))
            add("Refresh", t.refresh, "F5")
            add("Show hidden: " + ("off" if self.show_hidden else "on"), self.toggle_hidden, "Ctrl+H")
            if t.path:
                m.add_separator()
                add("Properties", lambda: self.properties(None), "Alt+Enter")
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    # ---- properties
    def properties(self, ents=None):
        t = self.cur
        if ents is None or isinstance(ents, tk.Event):
            ents = t.selected()
        if not ents:
            if not t.path:
                return
            ents = [Entry(t.path)]
        top = tk.Toplevel(self)
        top.title("PROPERTIES")
        top.configure(bg=BG)
        top.transient(self)
        tx = tk.Text(top, width=76, height=14, bg=BG, fg=FG, insertbackground=FG, relief="flat",
                     highlightthickness=1, highlightbackground=BG, highlightcolor=BG, font=self.font,
                     wrap="none", padx=8, pady=8, selectbackground=SEL, selectforeground=SELTXT)
        tx.pack(fill="both", expand=True, padx=6, pady=6)
        lines = []
        if len(ents) == 1:
            e = ents[0]
            try:
                st = os.stat(e.path)
            except OSError:
                st = None
            lines += [f"Name       : {e.name}", f"Path       : {e.path}", f"Type       : {e.type}"]
            if e.size_text is not None:
                lines.append(f"Space      : {e.size_text}")
            if st:
                lines.append(f"Created    : {fmt_time(getattr(st, 'st_birthtime', st.st_ctime), True)}")
                lines.append(f"Modified   : {fmt_time(st.st_mtime, True)}")
                lines.append(f"Accessed   : {fmt_time(st.st_atime, True)}")
                a = getattr(st, "st_file_attributes", 0)
                flags = "".join(c for c, mk in (("R", stat.FILE_ATTRIBUTE_READONLY),
                                                ("H", stat.FILE_ATTRIBUTE_HIDDEN),
                                                ("S", stat.FILE_ATTRIBUTE_SYSTEM),
                                                ("A", stat.FILE_ATTRIBUTE_ARCHIVE)) if a & mk)
                lines.append(f"Attributes : {flags or '-'}")
        else:
            lines.append(f"Items      : {len(ents)}")
        tx.insert("end", "\n".join(lines) + "\n")
        need_job = any(e.is_dir and e.size_text is None for e in ents) or len(ents) > 1
        if not need_job:
            n = ents[0].size
            if ents[0].size_text is None:
                tx.insert("end", f"Size       : {n:,} bytes ({fmt_big(n)})\n")
        else:
            tx.insert("end", "Size       : calculating...\n", "size")

            def job():
                tot = fi = di = 0
                for e in ents:
                    if e.is_dir and e.size_text is None:
                        a, b, c = tree_size(e.path)
                        tot += a
                        fi += b
                        di += c
                    elif not e.is_dir:
                        tot += e.size
                        fi += 1
                return tot, fi, di

            def done(res, err):
                if res is None:
                    return
                tot, fi, di = res
                try:
                    r = tx.tag_ranges("size")
                    tx.config(state="normal")
                    tx.delete(r[0], r[1])
                    tx.insert(r[0], f"Size       : {tot:,} bytes ({fmt_big(tot)})\n"
                                    f"Contains   : {fi:,} files, {di:,} folders\n")
                    tx.config(state="disabled")
                except (tk.TclError, IndexError):
                    pass

            self.run_bg(job, done, "Sizing")
        tx.config(state="disabled")
        top.bind("<Escape>", lambda e: top.destroy())
        top.bind("<Return>", lambda e: top.destroy())
        top.focus_set()

    # ---- keyboard
    def keys(self):
        def B(seq, fn, entry_ok=False):
            def h(_ev):
                try:
                    f = self.focus_get()
                except Exception:  # noqa: BLE001
                    f = None
                if f is not None and f.winfo_toplevel() is not self:
                    return None
                if not entry_ok and (isinstance(f, tk.Entry) or f is self.tv):
                    return None
                fn()
                return "break"
            self.bind_all(seq, h)

        self.bind_all("<Control-MouseWheel>", lambda e: self.zoom(1 if e.delta > 0 else -1))
        self.bind_all("<Control-Button-4>", lambda e: self.zoom(1))
        self.bind_all("<Control-Button-5>", lambda e: self.zoom(-1))
        self.bind_all("<Control-0>", lambda e: self.zoom(BASE_SIZE - FONT_SIZE))
        B("<Control-c>", lambda: self.set_clip("copy"))
        B("<Control-x>", lambda: self.set_clip("cut"))
        B("<Control-v>", self.paste)
        B("<Control-a>", self.select_all)
        B("<Control-z>", self.undo_last)
        B("<F2>", self.rename)
        B("<Delete>", self.delete)
        B("<Shift-Delete>", lambda: self.delete(True))
        B("<Control-Shift-N>", lambda: self.new_item("dir"))
        B("<Control-Shift-C>", self.copy_path)
        B("<Alt-Return>", self.properties)
        B("<F5>", lambda: self.cur.refresh(), True)
        B("<Control-r>", lambda: self.cur.refresh(), True)
        B("<Alt-Left>", lambda: self.cur.step(-1), True)
        B("<Alt-Right>", lambda: self.cur.step(1), True)
        B("<Alt-Up>", lambda: self.cur.up(), True)
        B("<Control-t>", lambda: self.new_tab(self.cur.path), True)
        B("<Control-w>", self.close_tab, True)
        B("<Control-h>", self.toggle_hidden, True)
        B("<Control-greater>", self.toggle_hidden, True)
        for seq in ("<Control-l>", "<Alt-d>", "<F4>"):
            B(seq, self.focus_addr, True)
        for seq in ("<Control-f>", "<Control-e>"):
            B(seq, self.focus_search, True)

    def focus_addr(self):
        self.addr.focus_set()
        self.addr.selection_range(0, "end")

    def focus_search(self):
        self.search.focus_set()
        self.search.selection_range(0, "end")


def main():
    if NT:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    start = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else None
    load_colors()
    App(start).mainloop()


if __name__ == "__main__":
    main()