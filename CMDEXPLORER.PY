#!/usr/bin/env python3
"""CMD-style file explorer for Windows (black / white / Consolas).

Install:  pip install send2trash
Run:      python cmdexplorer.py [start_folder]
Right-click a file > Open with: pick a recent program, choose any .exe,
or use the Windows "How do you want to open this?" dialog.
Preview pane (toolbar P or Ctrl+Shift+P): shows the selected file's text,
image (PNG, GIF; other image types need Pillow) or details.
Right-click a column heading (Name, Date modified, Type, Size) to show or hide columns.
Network: the folders listed in NET_PATHS appear under Network in the folder tree.
Recent: folders you visit are listed under Recent (below Quick access). Right-click
Recent to set how many show (0-100). Mouse back/forward buttons step through history.
Drag out: select files and drag them onto another program or a folder in
Explorer, Google Drive, the desktop; they are copied. Needs:  pip install tkinterdnd2
(without it, drag out is off and the rest works as before).
Drop in: drag files from the file list onto a folder row in the folder tree to move
them (same drive) or copy them (another drive).
Tabs: drag a tab left/right to reorder it. Drag a tab out of the window to open it
in a new window; drop it on another window's tab bar to move it there. A window
that loses its last tab closes.
Item style: right-click a tab, a folder/file in the tree or a file in the list >
Font color / Font changes only that item.
Collapsed tab strips (Explorer and Editor): one shared width that fits one letter of the larger
tab font, so the first letter always shows; it follows Ctrl+wheel over either tab column.
Ctrl+0: the section under the mouse pointer (else the one last clicked) goes back to 100% zoom.
Pressed again where that section is already at 100%, it asks "Reset zoom for all sections to 100%?"
(Yes / No, default No); Yes returns every section of cmdexplorer to 100%.
Ctrl+Tab / Ctrl+Shift+Tab: next / previous tab of the section under the mouse pointer (else the
section with the keyboard focus): editor tabs in the MD editor, folder tabs in the file explorer.
Editor tabs: the tab of the file shown in the editor uses Editor: tabs > highlight color and
highlighted font color (expanded and collapsed). MD view code blocks have their own background.
Colours and font (toolbar C): each text element has font color, highlighted font color,
highlight color and background color. Explorer: text > highlight color = selected files and
folders; Editor: text > highlight color = selected text in the editor and MD view.
"""
import hashlib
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
import weakref
import ctypes
import ctypes.wintypes
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, colorchooser, filedialog, simpledialog

try:
    from send2trash import send2trash
except ImportError:  # delete-to-Recycle-Bin needs this
    send2trash = None

try:  # drag files out to other programs
    from tkinterdnd2 import COPY, DND_FILES, NONE, TkinterDnD
    RootBase = TkinterDnD.Tk
except ImportError:
    DND_FILES, COPY, NONE, RootBase = None, "copy", "none", tk.Tk

BG, FG = "#000000", "#c8c8c8"
SPLIT_PX = 3            # width of every pane divider (folder/file split and editor split)
SPLIT_BG = "#2a2a2a"    # divider colour, so the line is visible to aim at
SCROLL_BD = "#3a3a3a"                 # explorer scroll bar thumb colour; set in the colours dialog
SCROLL_BG = "#000000"                 # explorer scroll bar background
SCROLL_EDGE = "#000000"               # explorer scroll bar border
ADDR_FG = "#888888"               # address bar text
SEL, SELTXT = "#808080", "#f2f2f2"   # explorer menus: highlighted item (gray box, very light text)
XSEL_BG, XSEL_FG = "#808080", "#f2f2f2"   # file view: selected files and folders (Explorer: text)
TSEL_BG, TSEL_FG = "#808080", "#f2f2f2"   # folder pane: selected folder (Explorer: folder pane)
MENU_FG = "#c8c8c8"                       # explorer menus: item text (Explorer: menus)
TAB_BG, TAB_FG = BG, FG             # tab labels
ACT_BG, ACT_FG = SEL, SELTXT        # active tab
TREE_FG = FG                        # folder pane text (per-folder colours override it)
EDIT_EXT = {".py", ".txt", ".md"}   # opened in the docked editor instead of another program
DEFAULT_FG, DEFAULT_SEL = FG, SEL
FONT_SIZE = 11                 # base text size; Ctrl+wheel changes it
TREE_SIZE = FONT_SIZE          # folder tree text size; Ctrl+wheel over the tree changes only this
FONT_NAME = None               # chosen in C dialog; None = Consolas (or Courier New)
FONT_CHOICES = ["Consolas", "Cascadia Mono", "Courier New", "Lucida Console", "Century Gothic"]
BASE_SIZE = 11
ROW_EXTRA = 1                  # px added to the font's line height for rows and tabs (gap 1-5 px)
_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
COLOR_FILE = os.path.join(_LOCAL, "cmdexplorer", "colors.json")
PIN_FILE = os.path.join(_LOCAL, "cmdexplorer", "pins.json")
PIN_MARK = "\x00pinned"
RECENT_MARK = "\x00recent"
RECENT_FILE = os.path.join(_LOCAL, "cmdexplorer", "recent.json")
RECENT_KEEP = 100          # folders remembered (most recent first)
RECENT_COUNT = 5           # folders shown under Recent; set by right-click on Recent (0-100)
RECENT = []
OPENWITH_FILE = os.path.join(_LOCAL, "cmdexplorer", "openwith.json")
ITEM_STYLE_FILE = os.path.join(_LOCAL, "cmdexplorer", "itemstyle.json")
PREVIEW_TEXT_EXT = {".txt", ".md", ".py", ".csv", ".tsv", ".json", ".log", ".ini", ".cfg", ".bat",
                    ".cmd", ".ps1", ".xml", ".html", ".htm", ".js", ".css", ".yml", ".yaml", ".toml",
                    ".c", ".h", ".cpp", ".java", ".sql", ".reg"}
PREVIEW_IMG_EXT = {".png", ".gif", ".jpg", ".jpeg", ".bmp", ".webp"}
PREVIEW_BYTES = 65536
VISIBLE_COLS = ["name", "date", "type", "size"]   # detail columns shown; name always on
DATE_SCALE = 1.0      # width of the Date modified column (Ctrl+wheel over that column); 0.10-2.0
NET_MARK = "\\x00network"
# Network folders (UNC paths) shown under Network in the folder tree. Add more here.
# Add your own, e.g.
# NET_PATHS = [r"\\fileserver", r"\\fileserver\share"]
NET_PATHS = []
SESSION_FILE = os.path.join(_LOCAL, "cmdexplorer", "session.json")
PIN_LABELS = {}   # Quick access labels: normalized path -> short name
NT = os.name == "nt"
INVALID = '<>:"/\\|?*'
DRIVE_TYPES = {2: "Removable", 3: "Local Disk", 4: "Network", 5: "CD-ROM", 6: "RAM Disk"}
_NUM = re.compile(r"(\d+)")

# ---- shared state (all windows)
ROOT = None            # hidden Tk root that owns every window
ED = None              # the markdown editor; one pane per explorer window
FONT = None            # one font object shared by all windows; Ctrl+wheel changes it
WINDOWS = []           # open App windows, in creation order
PINS = []              # Quick access list, shared by all windows
RECENT_SHARED = None
SHARED = {"clip": None, "undo": []}   # clipboard (Move/Copy) and undo stack, shared by all windows
ITEM_STYLE = {}        # norm(path) -> {"fg": "#rrggbb", "font": family}, per item
_FONTS = {}            # family -> tkfont.Font used by items with their own font
TREE_FONT = None       # font of the folder tree only (family follows FONT)
SIDE = {"explorer": False, "editor": False}   # each column: kept open (Ctrl+B over it), or hides until hovered


def valid_hex(text):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (text or "").strip())
    return ("#" + m.group(1).lower()) if m else None


def text_on(hexc):
    """Readable text color for a given background: dark on light, light on dark."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return "#101010" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#f2f2f2"


def load_colors():
    global FG, BG, SEL, SELTXT, TAB_BG, TAB_FG, ACT_BG, ACT_FG, TREE_FG, FONT_SIZE, FONT_NAME, VISIBLE_COLS, TREE_SIZE, DATE_SCALE, SCROLL_BD, SCROLL_BG, SCROLL_EDGE, SPLIT_BG
    global XSEL_BG, XSEL_FG, TSEL_BG, TSEL_FG, MENU_FG
    SELTXT = text_on(SEL)
    try:
        with open(COLOR_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        FG = valid_hex(d.get("fg")) or FG
        BG = valid_hex(d.get("bg")) or BG
        SEL = valid_hex(d.get("sel")) or SEL
        SELTXT = valid_hex(d.get("sel_txt")) or text_on(SEL)
        TAB_BG = valid_hex(d.get("tab_bg")) or BG
        TAB_FG = valid_hex(d.get("tab_fg")) or FG
        ACT_BG = valid_hex(d.get("act_bg")) or SEL
        ACT_FG = valid_hex(d.get("act_fg")) or SELTXT
        TREE_FG = valid_hex(d.get("tree_fg")) or FG
        SCROLL_BD = valid_hex(d.get("scroll_bd")) or SCROLL_BD
        SCROLL_BG = valid_hex(d.get("scroll_bg")) or SCROLL_BG
        SCROLL_EDGE = valid_hex(d.get("scroll_edge")) or SCROLL_EDGE
        SPLIT_BG = valid_hex(d.get("split_bg")) or SPLIT_BG
        MENU_FG = valid_hex(d.get("menu_fg")) or FG
        if SEL.lower() == BG.lower():          # a highlight equal to the background is invisible
            SEL = EXPLORER_DEFAULTS["SEL"]
            SELTXT = EXPLORER_DEFAULTS["SELTXT"]
        # selection highlights (rev15): a file saved before rev15 has none; start from the old shared
        # highlight, unless it matches the background (that made the selection invisible)
        old_bg = SEL if SEL.lower() != BG.lower() else EXPLORER_DEFAULTS["SEL"]
        old_fg = SELTXT if old_bg == SEL else text_on(old_bg)
        XSEL_BG = valid_hex(d.get("xsel_bg")) or old_bg
        XSEL_FG = valid_hex(d.get("xsel_fg")) or old_fg
        TSEL_BG = valid_hex(d.get("tsel_bg")) or old_bg
        TSEL_FG = valid_hex(d.get("tsel_fg")) or old_fg
        FONT_SIZE = max(6, min(48, int(d.get("size", FONT_SIZE))))
        TREE_SIZE = max(6, min(48, int(d.get("tree_size", TREE_SIZE))))
        DATE_SCALE = max(0.10, min(2.0, float(d.get("date_scale", DATE_SCALE))))
        if isinstance(d.get("font"), str) and d.get("font"):
            FONT_NAME = d["font"]
        if isinstance(d.get("cols"), list):
            cols = [c for c in ("name", "date", "type", "size") if c in d["cols"]]
            VISIBLE_COLS = ["name"] + [c for c in cols if c != "name"]
    except Exception:  # noqa: BLE001
        pass


def save_colors():
    try:
        os.makedirs(os.path.dirname(COLOR_FILE), exist_ok=True)
        with open(COLOR_FILE, "w", encoding="utf-8") as f:
            json.dump({"fg": FG, "bg": BG, "sel": SEL, "sel_txt": SELTXT,
                       "tab_bg": TAB_BG, "tab_fg": TAB_FG, "act_bg": ACT_BG, "act_fg": ACT_FG, "tree_fg": TREE_FG,
                       "size": FONT_SIZE, "tree_size": TREE_SIZE, "font": FONT_NAME, "cols": VISIBLE_COLS,
                       "date_scale": DATE_SCALE, "scroll_bd": SCROLL_BD,
                       "scroll_bg": SCROLL_BG, "scroll_edge": SCROLL_EDGE, "split_bg": SPLIT_BG,
                       "xsel_bg": XSEL_BG, "xsel_fg": XSEL_FG, "tsel_bg": TSEL_BG, "tsel_fg": TSEL_FG,
                       "menu_fg": MENU_FG}, f)
    except Exception:  # noqa: BLE001
        pass


# ----------------------------------------------------------------- helpers
def load_pins():
    global PIN_LABELS
    try:
        with open(PIN_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(d, dict):
        return []
    labels = d.get("labels", {})
    PIN_LABELS = {k: v for k, v in labels.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(labels, dict) else {}
    return [p for p in d.get("pins", []) if isinstance(p, str)]


def save_pins(pins):
    try:
        os.makedirs(os.path.dirname(PIN_FILE), exist_ok=True)
        with open(PIN_FILE, "w", encoding="utf-8") as f:
            json.dump({"pins": pins, "labels": PIN_LABELS}, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


def load_openwith():
    try:
        with open(OPENWITH_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return [p for p in d.get("apps", []) if isinstance(p, str) and os.path.exists(p)][:8]
    except Exception:  # noqa: BLE001
        return []


def save_openwith(apps):
    try:
        os.makedirs(os.path.dirname(OPENWITH_FILE), exist_ok=True)
        with open(OPENWITH_FILE, "w", encoding="utf-8") as f:
            json.dump({"apps": apps}, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


def load_item_style():
    global ITEM_STYLE
    try:
        with open(ITEM_STYLE_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:  # noqa: BLE001
        return
    if isinstance(d, dict):
        ITEM_STYLE = {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, dict)}


def save_item_style():
    try:
        os.makedirs(os.path.dirname(ITEM_STYLE_FILE), exist_ok=True)
        with open(ITEM_STYLE_FILE, "w", encoding="utf-8") as f:
            json.dump(ITEM_STYLE, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


def load_recent():
    global RECENT, RECENT_COUNT
    try:
        with open(RECENT_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception:  # noqa: BLE001
        return
    if not isinstance(d, dict):
        return
    RECENT = [p for p in d.get("items", []) if isinstance(p, str)][:RECENT_KEEP]
    c = d.get("count", RECENT_COUNT)
    if isinstance(c, int) and not isinstance(c, bool):
        RECENT_COUNT = max(0, min(100, c))


def save_recent():
    try:
        os.makedirs(os.path.dirname(RECENT_FILE), exist_ok=True)
        with open(RECENT_FILE, "w", encoding="utf-8") as f:
            json.dump({"items": RECENT, "count": RECENT_COUNT}, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


def load_session():
    try:
        with open(SESSION_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def load_sessions():
    """List of saved windows: each {"tabs", "active", "expanded"}. Reads the old one-window format too."""
    d = load_session()
    if isinstance(d.get("windows"), list):
        return [w for w in d["windows"] if isinstance(w, dict)]
    if d.get("tabs"):
        return [d]
    return []


def save_session(states):
    try:
        os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
        with open(SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump({"windows": states}, f, indent=1)
    except Exception:  # noqa: BLE001
        pass


def norm(p):
    return os.path.normcase(os.path.normpath(p)) if p else ""


def item_font(family):
    """Font object for an item that has its own family; size follows the global size."""
    f = _FONTS.get(family)
    if f is None:
        f = tkfont.Font(family=family, size=FONT_SIZE)
        _FONTS[family] = f
    return f


_MEASURE_FONTS = {}    # (family, size) -> tkfont.Font, used only to measure the collapsed tab strips
STRIP_GLYPHS = "WM@"   # widest letters: the strip fits any first letter
STRIP_PAD = 2 * 8 + 2 * 2 + 4   # editor tab text padding (8 px each side), label border, 4 px spare


def collapsed_strip_w():
    """Width of the collapsed tab strips (Explorer and Editor share it): one letter of the larger of
    the two tab fonts, so the whole first letter shows at any font, size or zoom."""
    if ED is None:          # editor settings not loaded yet (start-up): use the saved defaults
        sizes, tab = ED_DEFAULTS["sizes"], (ED_DEFAULTS["fonts"]["tab"], ED_DEFAULTS["sizes"]["tab"])
    else:
        sizes, tab = ED.settings["sizes"], ED.font("tab")
    fam_x = FONT.actual("family") if FONT is not None else tab[0]
    fonts = [(fam_x, sizes.get("xtab", 10)), tab]
    glyph = 0
    for fam, size in fonts:
        f = _MEASURE_FONTS.get((fam, size))
        if f is None:
            f = tkfont.Font(family=fam, size=size)
            _MEASURE_FONTS[(fam, size)] = f
        glyph = max(glyph, max(f.measure(ch) for ch in STRIP_GLYPHS))
    return glyph + STRIP_PAD


def refresh_collapsed_strips():
    """Resize both collapsed strips after a font, size or zoom change."""
    for w in list(WINDOWS):
        try:
            w.side_apply()
        except (tk.TclError, AttributeError):
            pass
    for ew in list(getattr(ED, "windows", [])):
        try:
            ew.side_apply()
        except (tk.TclError, AttributeError):
            pass


def item_tag(widget, path):
    """Treeview tag holding this item's own color/font on that widget; () when it has none."""
    key = norm(path)
    st = ITEM_STYLE.get(key) if key else None
    if not st:
        return ()
    kw = {}
    if st.get("fg"):
        kw["foreground"] = st["fg"]
    if st.get("font"):
        kw["font"] = item_font(st["font"])
    if not kw:
        return ()
    tag = "s" + hashlib.md5(key.encode("utf-8", "replace")).hexdigest()[:12]
    widget.tag_configure(tag, **kw)
    return (tag,)


def sel_tag(widget, path, fg, bg):
    """Treeview tag for a selected row: highlighted font colour and highlight colour, item font kept."""
    st = ITEM_STYLE.get(norm(path)) if path else None
    fam = st.get("font") if st else None
    name = "xsel_" + (hashlib.md5(fam.encode("utf-8", "replace")).hexdigest()[:8] if fam else "plain")
    kw = {"foreground": fg, "background": bg}
    if fam:
        kw["font"] = item_font(fam)
    widget.tag_configure(name, **kw)
    return (name,)


def paint_selection(widget, painted, path_of, fg, bg, full=False):
    """Paint the selected rows of a Treeview through a row tag, so the highlight shows whatever the
    Tk version does with the style's selected state. painted: iids that carry the tag now."""
    try:
        now = set(widget.selection())
    except tk.TclError:
        return
    for iid in painted - now:
        if widget.exists(iid):
            p = path_of(iid)
            widget.item(iid, tags=item_tag(widget, p) if p else ())
    for iid in (now if full else now - painted):
        widget.item(iid, tags=sel_tag(widget, path_of(iid), fg, bg))
    painted.clear()
    painted.update(now)


def app_of(w):
    """The App window that widget w belongs to, or None (popups and other windows)."""
    if w is None:
        return None
    try:
        top = str(w.winfo_toplevel())
    except (tk.TclError, KeyError, AttributeError):
        return None
    for a in WINDOWS:
        if str(a) == top:
            return a
    return None


def pointer_app(e):
    try:
        w = ROOT.winfo_containing(e.x_root, e.y_root)
    except (tk.TclError, KeyError):
        w = None
    return app_of(w)


def window_at(x, y):
    """App window under screen point (x, y), or None when the point is outside every window."""
    if ROOT is None:
        return None
    try:
        w = ROOT.winfo_containing(x, y)
    except (tk.TclError, KeyError):
        return None
    return app_of(w)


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


def col_width(name, base):
    """Pixel width of a list column at the current text size; the date column also follows DATE_SCALE."""
    w = base * FONT_SIZE / BASE_SIZE
    return int(w * DATE_SCALE) if name == "date" else int(w)


def date_zoom(step, app=None):
    """Ctrl+wheel over the Date modified column: narrows or widens that column only."""
    global DATE_SCALE
    new = round(max(0.10, min(2.0, DATE_SCALE + 0.1 * step)), 2)
    if new == DATE_SCALE:
        return
    DATE_SCALE = new
    for w in list(WINDOWS):
        w.apply_widths()
    save_colors()
    target = app or (WINDOWS[0] if WINDOWS else None)
    if target is not None:
        target.msg(f"date column {int(DATE_SCALE * 100)}%")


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


SERVER_RE = re.compile(r"\\\\[^\\/]+")


def is_server_root(path):
    """\\server with no share: its shares are listed with 'net view'."""
    return bool(path) and SERVER_RE.fullmatch(path.rstrip("\\/")) is not None


def list_shares(server):
    """Share names on a server. scandir cannot list a server root, so 'net view' is used."""
    try:
        r = subprocess.run(["net", "view", server.rstrip("\\/")], capture_output=True, text=True,
                           timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return []
    names, on = [], False
    for line in r.stdout.splitlines():
        if line.startswith("---"):
            on = True
            continue
        if not on:
            continue
        if not line.strip() or line.lower().startswith("the command completed"):
            break
        name = re.split(r"\s{2,}", line.strip())[0]
        if name and not name.endswith("$"):
            names.append(name)
    return names


def load_dir(path):
    if not path:
        return [drive_entry(d) for d in list_drives()]
    if is_server_root(path):
        shares = list_shares(path)
        if not shares:
            raise OSError("no shares listed on this server (check network access)")
        return [Entry(os.path.join(path.rstrip("\\/"), n), n) for n in shares]
    out = []
    with os.scandir(path) as it:
        for de in it:
            out.append(Entry(de.path, de.name, de))
    return out


# --------------------------------------------------------------------- tab
class Tab:
    """One folder view. Its frame lives in the window's body; its tab label lives in the tab bar."""
    COLS = ("name", "date", "type", "size")
    LABELS = {"name": "Name", "date": "Date modified", "type": "Type", "size": "Size"}

    def __init__(self, app, path):
        self.app = app
        self.path = path
        self.history = [path]
        self.hidx = 0
        self.down = []      # folders left by going up; forward returns to them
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
        self.label = None
        self.last_click = ("", 0.0)     # (item, time) of the previous press, for slow-click rename
        self.rename_on_release = False
        self.painted = set()            # rows that carry the selection tag

        self.frame = tk.Frame(app.body, bg=BG)   # not packed until the tab is selected
        self.lv = ttk.Treeview(self.frame, columns=self.COLS, show="headings", selectmode="extended")
        vs = ThinScrollbar(self.frame, EXP_COLORS, self.lv.yview, area="explorer")
        self.vs = vs
        self.lv.configure(yscrollcommand=vs.set)
        hs = ThinScrollbar(self.frame, EXP_COLORS, self.lv.xview, horizontal=True, area="explorer")
        self.hs = hs
        self.lv.configure(xscrollcommand=hs.set)
        hs.pack(side="bottom", fill="x")
        vs.pack(side="right", fill="y")
        self.lv.pack(side="left", fill="both", expand=True)
        for c, w, a in (("name", 420, "w"), ("date", 170, "w"), ("type", 120, "w"), ("size", 190, "e")):
            self.lv.column(c, width=col_width(c, w), minwidth=col_width(c, w), anchor=a, stretch=(c == "name"))
            self.lv.heading(c, text=self.LABELS[c], anchor=a, command=lambda c=c: self.sort_by(c))
        self.lv.configure(displaycolumns=tuple(VISIBLE_COLS))

        lv = self.lv
        lv.bind("<Double-1>", self.on_double)
        lv.bind("<Return>", lambda e: (self.open_entries(self.selected()), "break")[1])
        lv.bind("<BackSpace>", lambda e: (self.step(-1), "break")[1])
        lv.bind("<Button-3>", self.on_rclick)
        lv.bind("<ButtonPress-1>", self.on_press)
        lv.bind("<B1-Motion>", self.on_motion)
        lv.bind("<ButtonRelease-1>", self.on_release)
        lv.bind("<<TreeviewSelect>>", lambda e: (self.paint_sel(), self.app.on_selection(self)))
        lv.bind("<Key>", self.on_key)
        lv.bind("<Escape>", lambda e: self.clear_filter())
        lv.bind("<Shift-MouseWheel>", lambda e: (lv.xview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        if DND_FILES:
            lv.drag_source_register(1, DND_FILES)
            lv.dnd_bind("<<DragInitCmd>>", self.drag_init)

    # ---- data
    def path_of(self, iid):
        try:
            i = int(iid)
        except ValueError:
            return ""
        return self.view[i].path if i < len(self.view) else ""

    def paint_sel(self, full=False):
        """Selected files and folders: Explorer: text highlighted font colour on highlight colour."""
        paint_selection(self.lv, self.painted, self.path_of, XSEL_FG, XSEL_BG, full)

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
        self.painted = set()
        pick = []
        for i, e in enumerate(self.view):
            st = e.size_text if e.size_text is not None else ("" if e.is_dir else fmt_size(e.size))
            self.lv.insert("", "end", iid=str(i), values=(e.disp, fmt_time(e.mtime), e.type, st),
                           tags=item_tag(self.lv, e.path))
            if norm(e.path) in sel:
                pick.append(str(i))
        if pick:
            self.lv.selection_set(pick)
        self.paint_sel()
        if pick and (had_pending or not keep):
            self.lv.see(pick[0])
        elif keep:
            self.lv.yview_moveto(y)
        self.update_headings()
        self.app.on_selection(self)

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
        self.app.note_recent(path)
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
        child = self.path
        if self.go(parent, select=[child]):
            self.down = (self.down + [child])[-100:]

    def forward(self):
        """Mouse forward: back into the folder left by an earlier up, if it is one level below here."""
        here = norm(self.path or "")
        for i in range(len(self.down) - 1, -1, -1):
            child = self.down[i]
            if norm(os.path.dirname(child)) == here:
                del self.down[i]
                self.go(child)
                return

    def refresh(self):
        if self.editing is not None:
            return
        moved = False
        if self.path:
            p = self.path
            while p and not (os.path.isdir(p) or is_server_root(p)):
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

    def open_entries(self, ents, editor=False):
        """Double-click or Enter opens a file in its own program. Ctrl+double-click
        (editor=True) opens it in the editor pane instead."""
        if not ents:
            return
        dirs = [e for e in ents if e.is_dir]
        files = [e for e in ents if not e.is_dir]
        if len(ents) == 1 and dirs:
            self.go(dirs[0].path)
            return
        for e in files:
            if editor:
                self.app.open_in_editor(e.path)
            else:
                self.app.open_path(e.path)
        for e in dirs:
            self.app.new_tab(e.path, switch=False)

    # ---- events
    def on_double(self, ev):
        if self.lv.identify_region(ev.x, ev.y) != "cell":
            return None
        iid = self.lv.identify_row(ev.y)
        if iid and int(iid) < len(self.view):
            ent = self.view[int(iid)]
            self.open_entries([ent], editor=bool(ev.state & 0x4))
        return "break"

    def on_rclick(self, ev):
        if self.lv.identify_region(ev.x, ev.y) == "heading":
            self.app.column_menu(ev)
            return "break"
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
        now = time.time()
        prev_iid, prev_t = self.last_click
        self.last_click = (iid, now)
        self.rename_on_release = False
        if iid and iid in self.lv.selection() and not (ev.state & 0x5):
            self.collapse = len(self.lv.selection()) > 1
            # a second single click on the lone selected item, after the double-click interval,
            # starts rename (as in Explorer); a faster click stays a double click and opens it
            gap_ms = (now - prev_t) * 1000
            if (iid == prev_iid and not self.collapse and self.path
                    and gap_ms >= double_click_ms()):
                self.rename_on_release = True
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
        if self.rename_on_release and self.press_iid:
            self.rename_on_release = False
            self.lv.after(1, self.rename_start)
        return None

    def drag_init(self, _ev=None):
        """Drag selected files out of this window: they are copied to the drop target."""
        paths = [e.path for e in self.selected() if e.path]
        if not paths:
            return (NONE, DND_FILES, ())
        return (COPY, DND_FILES, tuple(paths))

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


def double_click_ms():
    """The Windows double-click interval (Control Panel setting), or 500 ms elsewhere."""
    if NT:
        try:
            return int(ctypes.windll.user32.GetDoubleClickTime())
        except Exception:  # noqa: BLE001
            pass
    return 500


def natkey(s):
    return [int(x) if i % 2 else x for i, x in enumerate(_NUM.split(s.casefold()))]


def style_all():
    """Global ttk styles and the shared font. Row height = font line height + ROW_EXTRA."""
    st = ttk.Style(ROOT)
    st.theme_use("clam")
    TREE_FONT.configure(family=FONT.actual("family"))
    st.configure("Tree.Treeview", background=BG, fieldbackground=BG, foreground=TREE_FG, borderwidth=0,
                 rowheight=TREE_FONT.metrics("linespace") + ROW_EXTRA, font=TREE_FONT)
    st.map("Tree.Treeview", background=[("selected", TSEL_BG)], foreground=[("selected", TSEL_FG)])
    st.configure("TCombobox", fieldbackground=BG, background=BG, foreground=FG, arrowcolor=FG,
                 bordercolor=BG, lightcolor=BG, darkcolor=BG, selectbackground=BG, selectforeground=FG)
    st.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)],
           selectbackground=[("readonly", BG)], selectforeground=[("readonly", FG)])
    st.configure(".", background=BG, foreground=FG, fieldbackground=BG, font=FONT,
                 bordercolor=BG, lightcolor=BG, darkcolor=BG, troughcolor=BG, focuscolor=BG)
    st.configure("Treeview", background=BG, fieldbackground=BG, foreground=FG, borderwidth=0,
                 rowheight=FONT.metrics("linespace") + ROW_EXTRA, font=FONT)
    st.map("Treeview", background=[("selected", XSEL_BG)], foreground=[("selected", XSEL_FG)])
    st.configure("Treeview.Heading", background=BG, foreground=FG, relief="flat", borderwidth=0,
                 bordercolor=BG, lightcolor=BG, darkcolor=BG, font=FONT, padding=(4, 0))
    st.map("Treeview.Heading", background=[("active", SEL)], foreground=[("active", SELTXT)])
    for o in ("Vertical", "Horizontal"):
        st.configure(f"{o}.TScrollbar", background=BG, troughcolor=BG, bordercolor=SCROLL_BD,
                     arrowcolor=FG, lightcolor=SCROLL_BD, darkcolor=SCROLL_BD, gripcount=0, relief="flat")
        st.map(f"{o}.TScrollbar", background=[("active", SEL)], arrowcolor=[("active", SELTXT)])


def zoom_all(step, app=None):
    """Ctrl+wheel: change the text size of every window."""
    global FONT_SIZE
    new = max(6, min(48, FONT_SIZE + step))
    if new == FONT_SIZE:
        return
    FONT_SIZE = new
    FONT.configure(size=new)
    for f in _FONTS.values():
        f.configure(size=new)
    style_all()
    for w in list(WINDOWS):
        w.apply_widths()
    save_colors()
    target = app or (WINDOWS[0] if WINDOWS else None)
    if target is not None:
        target.msg(f"text size {new}")


def tree_zoom(step, app=None):
    """Ctrl+wheel over the folder tree: change only the tree's text size."""
    global TREE_SIZE
    new = max(6, min(48, TREE_SIZE + step))
    if new == TREE_SIZE:
        return
    TREE_SIZE = new
    TREE_FONT.configure(size=new)
    style_all()
    for w in list(WINDOWS):
        w.tree_fit()
    save_colors()
    target = app or (WINDOWS[0] if WINDOWS else None)
    if target is not None:
        target.msg(f"tree size {new}")


def ctrl_zoom(e, step):
    """Ctrl+wheel: the folder tree and toolbar zoom together; the editor tab bar zooms the editor's
    tab text; anywhere else zooms the file viewer alone."""
    app = pointer_app(e)
    try:
        w = ROOT.winfo_containing(e.x_root, e.y_root)
    except (tk.TclError, KeyError):
        w = None
    if w is not None:
        for pane in ED.windows:
            if under(w, pane.bar):              # the editor's tab column: its tab size only
                ED.zoom_tabs(step)
                return
        if app is not None and under(w, app.side):
            ED.zoom_xtab(step)                  # the explorer's tab column: its tab size only
            return
        if app is not None and (under(w, app.tree_pane) or under(w, app.toolbar)):
            tree_zoom(step, app)
            return
        if app is not None and app.cur is not None and under(w, app.cur.lv):
            lv = app.cur.lv
            col = lv.identify_column(e.x_root - lv.winfo_rootx())
            n = int(col[1:]) if col[1:].isdigit() else 0
            if 1 <= n <= len(VISIBLE_COLS) and VISIBLE_COLS[n - 1] == "date":
                date_zoom(step, app)
                return
        for pane in ED.windows:
            if under(w, pane.tab_strip):
                ED.zoom_tabs(step)
                return
    zoom_all(step, app)


def zoom_section(w):
    """Which zoom section widget w is in, matching the Ctrl+wheel areas: 'md' (MD view window),
    'edtabs' (editor tab column), 'editor' (editor text, line numbers and top bar), 'xtabs'
    (explorer tab column), 'tree' (folder tree and toolbar), 'files' (file view and the rest of
    the explorer), or None. The Date modified column ('date') is picked by ctrl_zero."""
    if w is None:
        return None
    for pane in list(ED.windows):
        if getattr(pane, "md_win", None) is not None and under(w, pane.md_win):
            return "md"
        if under(w, pane.bar) or under(w, pane.tab_strip):
            return "edtabs"
        if under(w, pane.win):
            return "editor"
    app = app_of(w)
    if app is None:
        return None
    if under(w, app.side):
        return "xtabs"
    if under(w, app.tree_pane) or under(w, app.toolbar):
        return "tree"
    return "files"


def _zoom_state():
    """(current, 100 %) value of every zoom section."""
    sz, d = ED.settings["sizes"], ED_DEFAULTS["sizes"]
    md = [p.md_delta for p in ED.windows]
    return {"files": (FONT_SIZE, BASE_SIZE), "tree": (TREE_SIZE, BASE_SIZE), "date": (DATE_SCALE, 1.0),
            "xtabs": (sz.get("xtab", 10), d["xtab"]), "edtabs": (sz["tab"], d["tab"]),
            "editor": (tuple(sz[k] for k in ("body", "linenum", "header")),
                       tuple(d[k] for k in ("body", "linenum", "header"))),
            "md": (tuple(md), tuple(0 for _ in md))}


def zoom_reset(section, app=None):
    """Return one zoom section to 100 %."""
    cur, base = _zoom_state()[section]
    if section == "files":
        zoom_all(BASE_SIZE - FONT_SIZE, app)
    elif section == "tree":
        tree_zoom(BASE_SIZE - TREE_SIZE, app)
    elif section == "date":
        date_zoom(round((1.0 - DATE_SCALE) * 10), app)
    elif section == "xtabs":
        ED.zoom_xtab(base - cur)
    elif section == "edtabs":
        ED.zoom_tabs(base - cur)
    elif section == "editor":
        ED.zoom(0)
    elif section == "md":
        for p in ED.windows:
            if p.md_delta:
                p._md_zoom(0)


def ctrl_zero(e=None):
    """Ctrl+0: the section under the mouse pointer (else the one with the keyboard focus) goes back
    to 100 %. Pressed again where that section is already at 100 %, it offers to reset every section."""
    try:
        px, py = ROOT.winfo_pointerx(), ROOT.winfo_pointery()
        w = ROOT.winfo_containing(px, py)
    except (tk.TclError, KeyError):
        px = py = 0
        w = None
    section = zoom_section(w)
    if section is None:
        try:
            w = ROOT.focus_get()
        except (tk.TclError, KeyError):
            w = None
        section = zoom_section(w)
    if section is None:
        w = getattr(e, "widget", None)
        section = zoom_section(w) or "files"
    app = app_of(w)
    if section == "files" and app is not None and app.cur is not None and under(w, app.cur.lv):
        lv = app.cur.lv
        col = lv.identify_column(px - lv.winfo_rootx())
        n = int(col[1:]) if col[1:].isdigit() else 0
        if 1 <= n <= len(VISIBLE_COLS) and VISIBLE_COLS[n - 1] == "date":
            section = "date"
    cur, base = _zoom_state()[section]
    if cur != base:
        zoom_reset(section, app)
        return "break"
    if all(c == b for c, b in _zoom_state().values()):
        if app is not None:
            app.msg("zoom is 100% everywhere")
        return "break"
    try:
        parent = w.winfo_toplevel() if w is not None else None
    except tk.TclError:
        parent = None
    if messagebox.askyesno("Reset zoom", "Reset zoom for all sections to 100%?",
                           default=messagebox.NO, parent=parent):
        for sec in ("files", "tree", "date", "xtabs", "edtabs", "editor", "md"):
            c, b = _zoom_state()[sec]
            if c != b:
                zoom_reset(sec, app)
    return "break"


def under(w, anc):
    while w is not None:
        if str(w) == str(anc):
            return True
        w = w.master
    return False


def pane_wheel(e):
    """Mouse wheel scrolls the pane under the pointer, not the pane with keyboard focus."""
    if e.state & 0x4:          # Ctrl held: left to the zoom binding
        return None
    try:
        w = ROOT.winfo_containing(e.x_root, e.y_root)
    except (tk.TclError, KeyError):
        w = None
    app = app_of(w)
    if app is None:
        return None
    target = None
    if under(w, app.tree_pane):
        target = app.tv
    else:
        for t in app.tabs:
            if under(w, t.frame):
                target = t.lv
                break
    if target is not None:
        target.yview_scroll(-(e.delta // 120) or (-1 if e.delta > 0 else 1), "units")
    return "break"


ICON_IMG = None


def app_icon(master):
    """Plain black square used as the window icon in place of Tk's default feather."""
    global ICON_IMG
    if ICON_IMG is None:
        ICON_IMG = tk.PhotoImage(master=master, width=32, height=32)
        ICON_IMG.put("#000000", to=(0, 0, 32, 32))
    return ICON_IMG


def add_tip(widget, text):
    """Hover label: shows the text below the widget after a short pause."""
    job = {"after": None, "win": None}

    def show():
        job["after"] = None
        if job["win"] is not None:
            return
        tip = tk.Toplevel(widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry("+%d+%d" % (widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height() + 2))
        tk.Label(tip, text=text, bg=BG, fg=FG, font=TREE_FONT, padx=6, pady=2,
                 bd=1, relief="solid").pack()
        job["win"] = tip

    def enter(_e):
        job["after"] = widget.after(500, show)

    def leave(_e):
        if job["after"] is not None:
            widget.after_cancel(job["after"])
            job["after"] = None
        if job["win"] is not None:
            job["win"].destroy()
            job["win"] = None

    widget.bind("<Enter>", enter, add="+")
    widget.bind("<Leave>", leave, add="+")


class MenuPop:
    """Click the hamburger to open a menu under it: names on the left, shortcuts on the right.
    Click the hamburger again, or anywhere else in its window, to close it."""

    def __init__(self, anchor, items_fn):
        self.anchor = anchor
        self.items_fn = items_fn
        self.win = None
        self.bound = False
        anchor.bind("<Button-1>", lambda e: self.toggle(), add="+")

    def is_open(self):
        try:
            return self.win is not None and self.win.winfo_ismapped()
        except tk.TclError:
            return False

    def toggle(self):
        if self.is_open():
            self.hide()
        else:
            self.show()

    def show(self):
        if self.win is None or not self.win.winfo_exists():
            self.win = tk.Toplevel(self.anchor)
            self.win.overrideredirect(True)
            self.win.configure(bg=BG)
            self.win.withdraw()
        for child in self.win.winfo_children():
            child.destroy()
        for item in self.items_fn():
            if item is None:
                tk.Frame(self.win, bg=SPLIT_BG, height=1).pack(side="top", fill="x", pady=3)
                continue
            name, accel, fn = item
            row = tk.Frame(self.win, bg=BG)
            row.pack(side="top", fill="x")
            left = tk.Label(row, text=name, bg=BG, fg=MENU_FG, anchor="w", justify="left",
                            font=TREE_FONT, padx=12, pady=3, cursor="hand2")
            right = tk.Label(row, text=accel, bg=BG, fg=ADDR_FG, anchor="e", font=TREE_FONT,
                             padx=12, pady=3, cursor="hand2")
            left.pack(side="left", fill="both", expand=True)
            right.pack(side="right")

            def paint(on, r=row, a=left, b=right):
                bg, fg = (SEL, SELTXT) if on else (BG, MENU_FG)
                for x in (r, a, b):
                    x.configure(bg=bg)
                a.configure(fg=fg)
                b.configure(fg=fg)
            for w in (row, left, right):
                w.bind("<Enter>", lambda e, p=paint: p(True))
                w.bind("<Leave>", lambda e, p=paint: p(False))
                w.bind("<Button-1>", lambda e, f=fn: (self.hide(), f()))
        self.win.geometry("+%d+%d" % (self.anchor.winfo_rootx(),
                                      self.anchor.winfo_rooty() + self.anchor.winfo_height()))
        self.win.deiconify()
        self.win.lift()
        if not self.bound:
            self.anchor.winfo_toplevel().bind("<Button-1>", self._outside, add="+")
            self.bound = True

    def _outside(self, e):
        if not self.is_open():
            return
        px, py = self.anchor.winfo_pointerxy()
        ax, ay = self.anchor.winfo_rootx(), self.anchor.winfo_rooty()
        if ax <= px < ax + self.anchor.winfo_width() and ay <= py < ay + self.anchor.winfo_height():
            return                  # the hamburger itself toggles
        self.hide()

    def hide(self):
        if self.win is not None:
            try:
                self.win.withdraw()
            except tk.TclError:
                pass


class Invoker:
    """Lets an Alt-letter shortcut run a menu command, as a button's invoke() did."""

    def __init__(self, fn):
        self.invoke = fn


class HoverPop:
    """A borderless panel that opens under an anchor widget while the pointer is over the anchor
    or the panel. It closes when the pointer is in neither, unless pinned (then it stays open)."""

    def __init__(self, anchor, pinned_fn):
        self.anchor = anchor
        self.pinned_fn = pinned_fn
        self.win = tk.Toplevel(anchor)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BG)
        self.shown = False
        self.job = None
        anchor.bind("<Enter>", lambda e: self.show(), add="+")

    def _within(self, w, px, py):
        x, y = w.winfo_rootx(), w.winfo_rooty()
        return x <= px < x + w.winfo_width() and y <= py < y + w.winfo_height()

    def _pointer_inside(self):
        try:
            px, py = self.win.winfo_pointerxy()
            return self._within(self.anchor, px, py) or (self.shown and self._within(self.win, px, py))
        except tk.TclError:
            return False

    def show(self):
        if not self.shown:
            self.win.geometry("+%d+%d" % (self.anchor.winfo_rootx(),
                                          self.anchor.winfo_rooty() + self.anchor.winfo_height()))
            self.win.deiconify()
            self.win.lift()
            self.shown = True
        self.schedule()

    def schedule(self):
        if self.job is None:
            self.job = self.win.after(100, self.tick)

    def tick(self):
        self.job = None
        try:
            if not self.shown:
                return
            if self.pinned_fn() or self._pointer_inside():
                self.schedule()
            else:
                self.hide()
        except tk.TclError:          # window already destroyed
            pass

    def hide(self):
        self.shown = False
        try:
            self.win.withdraw()
        except tk.TclError:
            pass

    def refresh(self):
        """Called when the pin changes: pinned keeps the panel open, unpinned lets it close."""
        if self.pinned_fn():
            self.show()
        elif self.shown:
            self.schedule()


class App(tk.Toplevel):
    """One explorer window: a folder tree on the left, a row of tabs and their folder views on the right."""

    def __init__(self, start=None, seed=None, pos=None):
        super().__init__(ROOT)
        self.title("EXPLORER")
        self.iconphoto(False, app_icon(self))
        self.geometry("1180x700" + (f"+{int(pos[0])}+{int(pos[1])}" if pos else ""))
        self.minsize(640, 360)
        self.configure(bg=BG)
        self.font = FONT
        self.show_hidden = False
        self.tabs = []             # Tab objects in tab-bar order
        self.cur = None            # selected Tab
        self.busy = 0
        self.q = queue.Queue()
        self._mid = None
        self._lock = False
        self.tpath = {}
        self.tpainted = set()   # folder rows that carry the selection tag
        self.unloaded = set()
        self.apps = load_openwith()     # recently used "Open with" programs
        self.preview_on = False         # preview pane shown or hidden
        self.pv_photo = None            # keeps the preview image alive
        self._tdrag = None              # tab being dragged in this window
        self.tree_on = bool((seed or {}).get("tree_on", True))
        self.saved_layout = (seed or {}).get("editor") or {}
        self.build_viewbar()
        self.build(start, seed)
        self.build_editor()
        self.keys()
        WINDOWS.append(self)
        self.after(300, self.dark_titlebar)
        self.after(100, self.pump)
        self.after(1500, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.on_quit)

    # ---- editor pane and view modes (explorer, editor or both; dock side)
    def build_viewbar(self):
        lay = self.saved_layout
        self.view_mode = lay.get("view") if lay.get("view") in ("explorer", "both", "editor") else "both"
        self.dock = lay.get("dock") if lay.get("dock") in ("left", "right", "top", "bottom") else "right"
        size = lay.get("size")
        self.ed_size = max(160, min(int(size), 2000)) if isinstance(size, int) else 520

    def build_editor(self):
        self.pane = ED.new_window(host=self)
        self.pane.hide_cb = self.hide_editor
        self.splitter = tk.Frame(self, bg=SPLIT_BG, width=SPLIT_PX, height=1)
        self.splitter.bind("<B1-Motion>", self.drag_split)
        self.splitter.bind("<Enter>", self.splitter_cursor)
        self.layout_panes()

    def splitter_cursor(self, _ev=None):
        self.splitter.config(cursor="sb_h_double_arrow" if self.dock in ("left", "right")
                             else "sb_v_double_arrow")

    def layout_panes(self):
        self.sync_merge()
        self.pw.pack_forget()
        self.pane.win.pack_forget()
        self.splitter.pack_forget()
        if self.view_mode == "explorer":
            self.pw.pack(fill="both", expand=True)
            return
        if self.view_mode == "editor":
            self.pane.win.pack(fill="both", expand=True)
            return
        side = self.dock
        if side in ("left", "right"):
            self.pane.win.configure(width=self.ed_size)
            self.pane.win.pack_propagate(False)
            self.pane.win.pack(side=side, fill="y")
            self.splitter.configure(width=SPLIT_PX)
            self.splitter.pack(side=side, fill="y")
        else:
            self.pane.win.configure(height=self.ed_size)
            self.pane.win.pack_propagate(False)
            self.pane.win.pack(side=side, fill="x")
            self.splitter.configure(height=SPLIT_PX)
            self.splitter.pack(side=side, fill="x")
        self.pw.pack(fill="both", expand=True)

    def sync_merge(self):
        """Docked top or bottom: the editor's tabs move into this window's column, under the explorer's."""
        want = merged_on(self)
        key = (want, self.dock if want else None)
        if key == getattr(self, "_merged_key", None):
            return
        self._merged_key = key
        self._merged = want
        if want and self.winfo_height() > 400:
            # keep room for the explorer's tab list below or above the editor's section
            limit = self.winfo_height() - 260
            if self.ed_size > limit:
                self.ed_size = max(160, limit)
        if want:
            # the editor's tab section takes the same height and edge as the editor pane, so its top
            # border lines up with the editor's top border; the explorer section fills the rest
            self.ed_section.pack_propagate(False)
            self.ed_section.configure(height=self.ed_size)
            if self.dock == "top":
                self.ed_section.pack(side="top", fill="x", before=self.side_burger)
                self.ed_sep.pack(side="top", fill="x", before=self.side_burger)
            else:
                self.ed_section.pack(side="bottom", fill="x", before=self.side_tabs)
                self.ed_sep.pack(side="bottom", fill="x", before=self.side_tabs)
            self.pane.mount_bar(self.ed_section, merged=True)
        else:
            self.ed_sep.pack_forget()
            self.ed_section.pack_forget()
            self.pane.mount_bar(self.pane.win, merged=False)
        self.side_apply()
        self.pane.side_apply()

    def drag_split(self, e):
        ox, oy = self.winfo_rootx(), self.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        if self.dock == "left":
            size, limit = e.x_root - ox, w
        elif self.dock == "right":
            size, limit = ox + w - e.x_root, w
        elif self.dock == "top":
            size, limit = e.y_root - oy, h
        else:
            size, limit = oy + h - e.y_root, h
        self.ed_size = max(160, min(size, limit - 200))
        if self._merged:
            self.ed_section.configure(height=self.ed_size)
        if self.dock in ("left", "right"):
            self.pane.win.configure(width=self.ed_size)
        else:
            self.pane.win.configure(height=self.ed_size)

    def set_view(self, mode):
        self.view_mode = mode
        self.layout_panes()

    def set_dock(self, side):
        self.dock = side
        self.layout_panes()

    def dock_menu(self):
        m = self.mkmenu()
        for side in ("top", "bottom", "left", "right"):
            m.add_command(label=side.capitalize(), command=lambda s=side: self.dock_to(s))
        m.add_separator()
        m.add_command(label="Editor only", command=lambda: self.set_view("editor"))
        m.add_command(label="FE only", command=lambda: self.set_view("explorer"))
        try:
            m.tk_popup(self.side_burger.winfo_rootx(), self.side_burger.winfo_rooty() + self.side_burger.winfo_height())
        finally:
            m.grab_release()

    def dock_to(self, side):
        if self.view_mode == "explorer":
            self.view_mode = "both"
        self.set_dock(side)

    def hide_editor(self):
        self.set_view("explorer")

    def apply_widths(self):
        f = FONT_SIZE / BASE_SIZE
        for t in self.tabs:
            for c, w in (("name", 420), ("date", 170), ("type", 120), ("size", 190)):
                t.lv.column(c, width=col_width(c, w), minwidth=col_width(c, w))
        self.tree_fit()

    # ---- colors and font (apply to every window)
    def set_colors(self, fg, sel):
        global FG, SEL, SELTXT
        old_fg, old_sel, old_txt = FG, SEL, SELTXT
        new_txt = text_on(sel)
        pairs = (("fg", old_fg, fg), ("insertbackground", old_fg, fg),
                 ("selectbackground", old_sel, sel), ("activebackground", old_sel, sel),
                 ("selectforeground", old_txt, new_txt), ("activeforeground", old_txt, new_txt))
        for win in list(WINDOWS) or [self]:
            stack = [win]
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
        style_all()
        for win in list(WINDOWS):
            win.paint_tabs()
        save_colors()
        self.msg(f"colors set: font {fg}, highlight {sel}")

    def set_font(self, name):
        global FONT_NAME
        FONT_NAME = name
        FONT.configure(family=name)
        style_all()
        save_colors()

    def open_colors(self):
        unified_dialog(self)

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

    def mk_entry(self, parent, **kw):
        return tk.Entry(parent, bg=BG, fg=FG, insertbackground=FG, insertwidth=2, relief="flat",
                        highlightthickness=1, highlightbackground=BG, highlightcolor=BG,
                        selectbackground=SEL, selectforeground=SELTXT, font=self.font, **kw)

    def mk_btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg=BG, fg=FG, activebackground=SEL,
                         activeforeground=SELTXT, relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=BG, highlightcolor=BG, font=self.font, width=3,
                         takefocus=0, pady=0)

    def mkmenu(self, parent=None):
        return tk.Menu(parent or self, tearoff=0, bg=BG, fg=MENU_FG, activebackground=SEL,
                       activeforeground=SELTXT, bd=0, relief="flat", font=self.font)

    def run_menu(self, m, ev):
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    # ---- layout
    def build(self, start, seed):
        # far-left column: hamburger on top, then the nav buttons (when open) and the tab list
        self.side_pinned = bool((seed or {}).get("side_pinned", False))
        self.side_full = self.side_pinned
        self.side_w = int((seed or {}).get("side_w", 170))
        self.side = tk.Frame(self, bg=BG, width=self.side_collapsed_w())
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        self.side_edge = tk.Frame(self, bg=SPLIT_BG, width=SPLIT_PX, cursor="sb_h_double_arrow")
        self.side_edge.pack(side="left", fill="y")
        self.side_edge.bind("<B1-Motion>", self.side_drag)
        self.side_burger = tk.Label(self.side, text="\u2261", bg=BG, fg=FG, font=self.xtab_font(),
                                    cursor="hand2", padx=2)
        self.side_burger.pack(side="top", fill="x")
        add_tip(self.side_burger, "Menu  (Ctrl+B keeps the side column open)")
        self.side_menu = MenuPop(self.side_burger, self.explorer_menu_items)
        self.side_tabs = tk.Frame(self.side, bg=BG)
        self.side_tabs.pack(side="top", fill="both", expand=True)
        self.tabbar = self.side_tabs
        self.ed_sep = tk.Frame(self.side, bg=SPLIT_BG, height=SPLIT_PX)     # border, shown when docked top/bottom
        self.ed_section = tk.Frame(self.side, bg=BG)                        # editor tabs, shown when docked top/bottom
        self._merged = False
        self.side.bind("<Enter>", self.side_enter)
        self.side.bind("<Leave>", self.side_leave)
        self.side_apply()

        top = tk.Frame(self, bg=BG)
        top.pack(side="top", fill="x", padx=(0, 4), pady=(0, 1), before=self.side)
        # (symbol, tooltip, command, Alt key letter). Press and release Alt to show the letters.
        self.nav_rows = [("Show or hide the folder tree", "T", self.toggle_tree),
                         ("Back", "B", lambda: self.cur.step(-1)),
                         ("Forward", "F", lambda: self.cur.step(1)),
                         ("Up one folder", "U", lambda: self.cur.up()),
                         ("Show or hide hidden files", "H", self.toggle_hidden),
                         ("New tab", "N", lambda: self.new_tab(self.cur.path)),
                         ("Show or hide the preview pane", "P", self.toggle_preview),
                         ("Collapse the folder tree", "L", self.collapse_tree),
                         ("Colours and font", "C", self.open_colors),
                         ("Dock the editor...", "E", self.dock_menu)]
        self.alt_btns = [(key, Invoker(cmd)) for _name, key, cmd in self.nav_rows]
        tk.Label(top, text=">", bg=BG, fg=FG, font=self.font).pack(side="left", padx=(0, 1))
        self.sv = tk.StringVar()
        self.sv.trace_add("write", self.on_search_change)
        self.search = self.mk_entry(top, textvariable=self.sv, width=24)
        self.search.pack(side="right", padx=(6, 0))
        tk.Label(top, text="find:", bg=BG, fg=FG, font=TREE_FONT).pack(side="right", padx=(8, 3))
        self.addr = self.mk_entry(top)
        self.addr.configure(fg=ADDR_FG)
        self.addr.pack(side="left", fill="x", expand=True)
        self.addr.bind("<Return>", self.addr_go)
        self.addr.bind("<FocusIn>", lambda e: self.addr.after(1, lambda: self.addr.selection_range(0, "end")))
        self.addr.bind("<FocusOut>", lambda e: self.show_addr())
        self.addr.bind("<Escape>", lambda e: (self.show_addr(), self.cur.lv.focus_set(), "break")[2])
        self.search.bind("<Return>", lambda e: self.deep_search())
        self.search.bind("<Escape>", lambda e: (self.cur.clear_filter(), self.cur.lv.focus_set(), "break")[2])
        self.toolbar = top
        for child in top.winfo_children():
            child.configure(font=TREE_FONT)

        tk.Frame(self, bg=BG, height=1).pack(fill="x")

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(side="bottom", fill="x", before=self.side)
        tk.Frame(bottom, bg=BG, height=1).pack(fill="x")
        self.llbl = tk.Label(bottom, text="", bg=BG, fg=FG, anchor="w", font=TREE_FONT)
        self.llbl.pack(side="left", padx=6)
        self.rlbl = tk.Label(bottom, text="", bg=BG, fg=FG, anchor="e", font=TREE_FONT)
        self.rlbl.pack(side="right", padx=6)

        pw = tk.PanedWindow(self, orient="horizontal", bg=SPLIT_BG, sashwidth=SPLIT_PX, sashpad=0,
                            bd=0, sashrelief="flat")
        pw.pack(fill="both", expand=True)
        self.pw = pw
        left = tk.Frame(pw, bg=BG)
        self.tree_pane = left
        self.tv = ttk.Treeview(left, style="Tree.Treeview", show="tree", selectmode="browse")
        tvs = ThinScrollbar(left, EXP_COLORS, self.tv.yview, area="explorer")
        self.tvs = tvs
        self.tv.configure(yscrollcommand=tvs.set)
        tvh = ThinScrollbar(left, EXP_COLORS, self.tv.xview, horizontal=True, area="explorer")
        self.tvh = tvh
        self.tv.configure(xscrollcommand=tvh.set)
        tvh.pack(side="bottom", fill="x")
        tvs.pack(side="right", fill="y")
        self.tv.pack(side="left", fill="both", expand=True)
        self.tv.column("#0", width=int(260 * TREE_SIZE / BASE_SIZE), stretch=False)
        self.tv.bind("<<TreeviewOpen>>", self.on_tree_open)
        self.tv.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.tv.bind("<Double-1>", self.on_tree_double)
        self.tv.bind("<ButtonPress-1>", self.on_tree_press, add="+")
        self.tv.bind("<ButtonRelease-1>", self.on_tree_release, add="+")
        self.tree_last = ("", 0.0)      # (item, time) of the previous tree press, for slow-click rename
        self.tree_rename_iid = None
        self.tv.bind("<Button-3>", self.on_tree_rclick)
        self.tv.bind("<Shift-MouseWheel>", lambda e: (self.tv.xview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        if DND_FILES:
            self.tv.drop_target_register(DND_FILES)
            self.tv.dnd_bind("<<DropPosition>>", self.tree_drop_position)
            self.tv.dnd_bind("<<Drop>>", self.tree_drop)

        # right side: tab bar on top, the selected tab's folder view below it
        right = tk.Frame(pw, bg=BG)
        self.right_pane = right
        self.body = tk.Frame(right, bg=BG)
        self.body.pack(side="top", fill="both", expand=True)
        pw.add(left, width=260, minsize=120)
        pw.add(right, minsize=300, stretch="always")
        self.build_preview(pw)

        if not self.tree_on:
            pw.forget(left)
        self.build_tree()
        if seed and [p for p in seed.get("tabs", []) if isinstance(p, str)]:
            tabs = [p for p in seed.get("tabs", []) if isinstance(p, str)]
            active = seed.get("active", 0)
            for i, p in enumerate(tabs):
                self.new_tab(p, switch=(i == active))
            if self.cur is None and self.tabs:
                self.select_tab(self.tabs[0])
            self.restore_tree(seed.get("expanded", []))
        else:
            self.new_tab(start or os.path.expanduser("~"))

    # ---- folder tree
    def toggle_tree(self):
        """Show or hide the folder tree pane."""
        self.tree_on = not self.tree_on
        if self.tree_on:
            self.pw.add(self.tree_pane, before=self.right_pane, width=260, minsize=120)
        else:
            self.pw.forget(self.tree_pane)

    def tree_drop_position(self, ev):
        """Show the copy cursor only over a folder row in the tree."""
        return COPY if self.drop_target(ev.x_root, ev.y_root) else NONE

    def tree_drop(self, ev):
        """Files dropped on a folder row in the tree: move on the same drive, copy otherwise."""
        paths = [p for p in self.tk.splitlist(ev.data) if p]
        dest = self.drop_target(ev.x_root, ev.y_root)
        if not dest or not paths:
            return NONE
        same = os.path.splitdrive(paths[0])[0].lower() == os.path.splitdrive(dest)[0].lower()
        self.transfer(paths, dest, "cut" if same else "copy")
        return COPY

    def tree_widen(self, iid, text):
        """Grow the folder tree column so a long name can be scrolled to (never shrinks here)."""
        depth, p = 0, self.tv.parent(iid)
        while p:
            depth, p = depth + 1, self.tv.parent(p)
        need = TREE_FONT.measure(text) + 24 * (depth + 1) + 24
        if need > int(self.tv.column("#0", "width")):
            self.tv.column("#0", width=need)

    def tree_fit(self):
        """Column width = widest loaded name (after a font or zoom change)."""
        best = int(260 * TREE_SIZE / BASE_SIZE)

        def walk(parent, depth):
            nonlocal best
            for iid in self.tv.get_children(parent):
                best = max(best, TREE_FONT.measure(self.tv.item(iid, "text") or "") + 24 * (depth + 1) + 24)
                walk(iid, depth + 1)

        walk("", 0)
        self.tv.column("#0", width=best)

    def tree_add(self, parent, text, path):
        iid = self.tv.insert(parent, "end", text=text, tags=item_tag(self.tv, path))
        self.tree_widen(iid, text)
        self.tpath[iid] = path
        self.tv.insert(iid, "end", text="")
        self.unloaded.add(iid)
        return iid

    def build_tree(self):
        self.pin_root = self.tv.insert("", "end", text="Quick access", open=True)
        self.tpath[self.pin_root] = PIN_MARK
        self.recent_root = self.tv.insert("", "end", text="Recent", open=True)
        self.tpath[self.recent_root] = RECENT_MARK
        home = os.path.expanduser("~")
        self.tree_add("", os.path.basename(home) or home, home)
        for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
            p = os.path.join(home, n)
            if os.path.isdir(p):
                self.tree_add("", n, p)
        self.thispc = self.tree_add("", "This PC", "")
        self.tree_expand(self.thispc)
        self.tv.item(self.thispc, open=True)
        self.net_root = self.tv.insert("", "end", text="Network", open=True)
        self.tpath[self.net_root] = NET_MARK
        for p in NET_PATHS:
            self.tree_add(self.net_root, p, p)
        self.refresh_pins()
        self.refresh_recent()

    def refresh_pins(self):
        for k in self.tv.get_children(self.pin_root):
            self.tv.delete(k)
        for p in PINS:
            if not os.path.exists(p):
                continue
            name = os.path.basename(p.rstrip("\\/")) or p
            name = PIN_LABELS.get(norm(p), name)
            iid = self.tv.insert(self.pin_root, "end", text=name, tags=item_tag(self.tv, p))
            self.tpath[iid] = p

    def note_recent(self, path):
        """Remember a folder visited in any window (most recent first)."""
        global RECENT
        if not path or not (os.path.isdir(path) or is_server_root(path)):
            return
        key = norm(path)
        new = ([path] + [p for p in RECENT if norm(p) != key])[:RECENT_KEEP]
        if [norm(p) for p in new] == [norm(p) for p in RECENT]:
            return
        RECENT = new
        save_recent()
        for w in list(WINDOWS) + ([] if self in WINDOWS else [self]):
            w.refresh_recent()

    def refresh_recent(self):
        for k in self.tv.get_children(self.recent_root):
            self.tv.delete(k)
            self.tpath.pop(k, None)
        shown = 0
        for p in RECENT:
            if shown >= RECENT_COUNT:
                break
            if not (os.path.isdir(p) or is_server_root(p)):
                continue
            name = os.path.basename(p.rstrip("\\/")) or p
            iid = self.tv.insert(self.recent_root, "end", text=name, tags=item_tag(self.tv, p))
            self.tpath[iid] = p
            shown += 1

    def ask_recent_count(self):
        global RECENT_COUNT
        n = simpledialog.askinteger("Recent", "Folders to show under Recent (0-100):",
                                    initialvalue=RECENT_COUNT, minvalue=0, maxvalue=100, parent=self)
        if n is None:
            return
        RECENT_COUNT = n
        save_recent()
        for w in list(WINDOWS):
            w.refresh_recent()
        self.msg(f"recent: showing {n}")

    def toggle_pin(self, ents):
        paths = [e.path for e in ents if e.path]
        keys = {norm(p) for p in PINS}
        if paths and all(norm(p) in keys for p in paths):
            drop = {norm(p) for p in paths}
            PINS[:] = [p for p in PINS if norm(p) not in drop]
            verb = "removed from Quick access"
        else:
            for p in paths:
                if norm(p) not in keys and os.path.exists(p):
                    PINS.append(p)
                    keys.add(norm(p))
            verb = "added to Quick access"
        save_pins(PINS)
        for w in list(WINDOWS):
            w.refresh_pins()
        self.msg(f"{verb}: {len(paths)} item(s)")

    def tree_expand(self, iid):
        if iid not in self.unloaded:
            return
        self.unloaded.discard(iid)
        for k in self.tv.get_children(iid):
            self.tv.delete(k)
        path = self.tpath.get(iid)
        if path and is_server_root(path):
            for n in list_shares(path):
                self.tree_add(iid, n, os.path.join(path.rstrip("\\/"), n))
            return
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

    def tree_set_open(self, iid, on):
        if on:
            self.tree_expand(iid)
            self.tv.item(iid, open=True)
        else:
            self.tv.item(iid, open=False)

    def _is_open(self, iid):
        return self.tv.item(iid, "open") in (1, True, "1", "true", "True")

    def on_tree_open(self, _ev=None):
        for iid in [i for i in self.unloaded if self._is_open(i)]:
            self.tree_expand(iid)

    def tree_path_of(self, iid):
        p = self.tpath.get(iid)
        return "" if p in (None, PIN_MARK, NET_MARK, RECENT_MARK) else p

    def paint_tree_sel(self, full=False):
        """Selected folder: Explorer: folder pane highlighted font colour on highlight colour."""
        paint_selection(self.tv, self.tpainted, self.tree_path_of, TSEL_FG, TSEL_BG, full)

    def on_tree_select(self, _ev=None):
        self.paint_tree_sel()
        sel = self.tv.selection()
        if not sel or not self.cur:
            return
        p = self.tpath.get(sel[0])
        if p is None or p in (PIN_MARK, NET_MARK, RECENT_MARK) or norm(p) == norm(self.cur.path):
            return
        if os.path.isfile(p):
            return
        self.cur.go(p)

    def on_tree_double(self, ev):
        p = self.tpath.get(self.tv.identify_row(ev.y))
        if p and p not in (PIN_MARK, NET_MARK, RECENT_MARK) and os.path.isfile(p):
            self.open_path(p)
            return "break"
        return None

    def _tree_renamable(self, iid):
        """A folder in the tree that can be renamed: not Quick access, Recent, Network, This PC or a drive."""
        p = self.tpath.get(iid)
        if not p or p in (PIN_MARK, NET_MARK, RECENT_MARK) or is_server_root(p):
            return None
        if self.tv.parent(iid) in (self.pin_root, self.recent_root, self.net_root) or iid == self.thispc:
            return None
        if not os.path.isdir(p) or not os.path.basename(p.rstrip("\\/")):
            return None
        return p

    def on_tree_press(self, ev):
        iid = self.tv.identify_row(ev.y)
        now = time.time()
        prev, t = self.tree_last
        self.tree_last = (iid, now)
        self.tree_rename_iid = None
        if not iid or iid != prev or iid not in self.tv.selection():
            return
        if (now - t) * 1000 < double_click_ms() or not self._tree_renamable(iid):
            return
        self.tree_rename_iid = iid

    def on_tree_release(self, ev):
        iid, self.tree_rename_iid = self.tree_rename_iid, None
        if iid and self.tv.identify_row(ev.y) == iid:
            self.after(1, lambda: self.tree_rename_start(iid))

    def tree_rename_start(self, iid):
        p = self._tree_renamable(iid) if self.tv.exists(iid) else None
        if not p:
            return
        bb = self.tv.bbox(iid, "#0")
        if not bb:
            return
        x, y, w, h = bb
        name = os.path.basename(p.rstrip("\\/"))
        ent = self.mk_entry(self.tv)
        ent.configure(font=TREE_FONT)
        ent.insert(0, name)
        ent.selection_range(0, "end")
        ent.icursor("end")
        ent.place(x=x, y=y, width=max(w, 200), height=h)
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
            self.tv.focus_set()
            if new and new != name:
                self.tree_do_rename(iid, p, new)

        def cancel(_ev=None):
            if not done["v"]:
                done["v"] = True
                ent.destroy()
                self.editing = None
                self.tv.focus_set()
            return "break"

        ent.bind("<Return>", commit)
        ent.bind("<Escape>", cancel)
        ent.bind("<FocusOut>", commit)

    def tree_do_rename(self, iid, old, new):
        parent_dir = os.path.dirname(old.rstrip("\\/"))
        newpath = os.path.join(parent_dir, new)
        self.do_rename(Entry(old), new)
        if not os.path.isdir(newpath):
            return
        # repoint open tabs and this tree node at the new path
        for w in list(WINDOWS):
            for t in w.tabs:
                if t.path and norm(t.path) == norm(old):
                    t.path = newpath
                elif t.path and norm(t.path).startswith(norm(old).rstrip(os.sep) + os.sep):
                    t.path = newpath + t.path[len(old.rstrip("\\/")):]
        for k in self.tv.get_children(iid):
            self._drop_tree_node(k)
            self.tv.delete(k)
        self.tpath[iid] = newpath
        self.tv.item(iid, text=new, open=False)
        self.tree_widen(iid, new)
        self.unloaded.add(iid)
        self.tv.insert(iid, "end", text="")
        self.refresh_everywhere()

    def _drop_tree_node(self, iid):
        for k in self.tv.get_children(iid):
            self._drop_tree_node(k)
        self.unloaded.discard(iid)
        self.tpath.pop(iid, None)

    def on_tree_rclick(self, ev):
        iid = self.tv.identify_row(ev.y)
        p = self.tpath.get(iid) if iid else None
        if p == RECENT_MARK:
            m = self.mkmenu()
            m.add_command(label=f"Show how many ({RECENT_COUNT})...", command=self.ask_recent_count)
            self.run_menu(m, ev)
            return "break"
        if not p or p in (PIN_MARK, NET_MARK):
            return None
        self.tv.selection_set(iid)
        self.tree_menu(iid, p, ev, iid in self.tv.get_children(self.pin_root))
        return "break"

    def tree_menu(self, iid, p, ev, in_pins):
        """Right-click on a folder or file in the tree."""
        m = self.mkmenu()
        if in_pins:
            m.add_command(label="Rename...", command=lambda: self.rename_pin(p))
        m.add_command(label="Copy as path", command=lambda: self.copy_paths([p]))
        m.add_command(label="Move", command=lambda: self.set_clip_paths("cut", [p]))
        m.add_command(label="Move to...", command=lambda: self.move_to([p]))
        if os.path.isdir(p):
            m.add_separator()
            m.add_command(label="Expand", command=lambda: self.tree_set_open(iid, True))
            m.add_command(label="Collapse", command=lambda: self.tree_set_open(iid, False))
        m.add_separator()
        pinned = norm(p) in {norm(x) for x in PINS}
        m.add_command(label="Remove from Quick access" if pinned else "Add to Quick access",
                      command=lambda: self.toggle_pin([Entry(p)]))
        m.add_separator()
        m.add_command(label="Font color...", command=lambda: self.pick_item_color([p]))
        m.add_cascade(label="Font", menu=self.font_menu(m, [p]))
        self.run_menu(m, ev)

    def rename_pin(self, path):
        """Give a Quick access entry a short label. The folder path stays the same."""
        key = norm(path)
        cur = PIN_LABELS.get(key) or os.path.basename(path.rstrip("\\/")) or path
        new = simpledialog.askstring("Rename", "Label in Quick access (blank = folder name):",
                                     initialvalue=cur, parent=self)
        if new is None:
            return
        new = new.strip()
        if new:
            PIN_LABELS[key] = new
        else:
            PIN_LABELS.pop(key, None)
        save_pins(PINS)
        for w in list(WINDOWS):
            w.refresh_pins()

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

    def collapse_tree(self):
        def walk(parent):
            for iid in self.tv.get_children(parent):
                self.tv.item(iid, open=False)
                walk(iid)

        walk("")
        for top in (self.pin_root, self.recent_root, self.net_root, self.thispc):
            self.tv.item(top, open=True)

    # ---- tabs: tab bar, selection, reorder, move between windows
    def tab_text(self, t):
        n = os.path.basename(t.path.rstrip("\\/")) or t.path or "This PC"
        if not self.side_full:
            return n[:1]                 # collapsed column: first character only
        return n if len(n) <= 20 else n[:19] + "~"

    # ---- far-left column: hamburger, nav buttons and the tab list
    def side_collapsed_w(self):
        return collapsed_strip_w()

    def side_apply(self):
        """Show or hide the nav buttons and full tab names to match side_full; set the width."""
        open_ = self.side_full or (merged_on(self) and getattr(self.pane, "side_full", False))
        self.side.configure(width=self.side_w if open_ else self.side_collapsed_w())
        for t in getattr(self, "tabs", []):
            t.label.config(text=self.tab_text(t))

    def side_enter(self, _ev=None):
        if merged_on(self):
            merged_refresh(self)
            return
        if not self.side_full:
            set_sides_full(True)

    def side_leave(self, _ev=None):
        self.after(150, self.side_check)

    def side_check(self):
        """Collapse again when the pointer is no longer over the column (unless pinned)."""
        if merged_on(self):
            merged_refresh(self)
            return
        if self.side_pinned:
            return
        try:
            w = self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery())
        except (tk.TclError, KeyError):
            w = None
        inside = w is not None and under(w, self.side)
        if self.side_full != inside:
            set_sides_full(inside)

    @property
    def side_pinned(self):
        return SIDE["explorer"]

    @side_pinned.setter
    def side_pinned(self, v):
        SIDE["explorer"] = bool(v)

    def explorer_menu_items(self):
        items = [(name, "Alt+" + key, cmd) for name, key, cmd in self.nav_rows]
        items += [None, ("Keep side column open", "Ctrl+B", self.toggle_side_pin)]
        return items

    def hover_refresh(self):
        pass

    def toggle_side_pin(self):
        toggle_side(side_kind_at_pointer("explorer"))

    def side_drag(self, e):
        self.side_w = max(60, min(e.x_root - self.side.winfo_rootx(), 600))
        self.side_full = True
        self.side_apply()

    def make_label(self, t):
        lbl = tk.Label(self.tabbar, text=self.tab_text(t), bg=TAB_BG, fg=TAB_FG, font=self.xtab_font(),
                       padx=6, pady=0, bd=0, highlightthickness=0, cursor="hand2", anchor="w", justify="left")
        lbl.bind("<ButtonPress-1>", lambda e, t=t: self.tab_press(t, e))
        lbl.bind("<B1-Motion>", lambda e, t=t: self.tab_motion(t, e))
        lbl.bind("<ButtonRelease-1>", lambda e, t=t: self.tab_release(t, e))
        lbl.bind("<Button-2>", lambda e, t=t: self.close_tab(t))
        lbl.bind("<Button-3>", lambda e, t=t: self.tab_menu(t, e))
        return lbl

    def repack_tabs(self):
        for t in self.tabs:
            t.label.pack_forget()
        for t in self.tabs:
            t.label.pack(side="top", fill="x", pady=(0, 1))  # 1 px between tabs

    def xtab_font(self):
        """Explorer tab labels: the explorer's family at the explorer tab size, independent of the file view."""
        return (FONT.actual("family"), ED.settings["sizes"].get("xtab", 10))

    def paint_tabs(self):
        """Colors and fonts of every tab label: selected, normal, or the item's own style."""
        self.side_burger.config(font=self.xtab_font())
        for t in self.tabs:
            st = ITEM_STYLE.get(norm(t.path), {})
            font = item_font(st["font"]) if st.get("font") else self.xtab_font()
            if t is self.cur:
                t.label.config(text=self.tab_text(t), bg=ACT_BG, fg=ACT_FG, font=font)
            else:
                t.label.config(text=self.tab_text(t), bg=TAB_BG, fg=st.get("fg") or TAB_FG, font=font)

    def select_tab(self, t, focus=True):
        for x in self.tabs:
            if x is t:
                x.frame.pack(fill="both", expand=True)
            else:
                x.frame.pack_forget()
        self.cur = t
        t.refresh()
        self.tab_ui(t)
        self.update_status()
        self.update_preview()
        if focus:
            t.lv.focus_set()

    def new_tab(self, path=None, switch=True, hist=None, hidx=None, at=None):
        if path is None:
            path = self.cur.path if self.cur else os.path.expanduser("~")
        t = Tab(self, path)
        if at is None or at >= len(self.tabs):
            self.tabs.append(t)
        else:
            self.tabs.insert(max(0, at), t)
        t.label = self.make_label(t)
        self.repack_tabs()
        if not t.go(path, push=False):
            t.go("", push=False)
        if hist:
            t.history = list(hist)
            t.hidx = max(0, min(hidx or 0, len(t.history) - 1))
        if switch:
            self.select_tab(t)
        else:
            self.paint_tabs()
        return t

    def release_tab(self, t):
        """Take a tab out of this window (it is being moved elsewhere or torn off)."""
        i = self.tabs.index(t)
        was_cur = self.cur is t
        self.tabs.remove(t)
        t.frame.pack_forget()
        t.label.pack_forget()
        self.after_idle(lambda w=t.frame: w.destroy())
        self.after_idle(lambda w=t.label: w.destroy())
        if not self.tabs:
            self.cur = None
            self.after_idle(self.close_window)
            return
        if was_cur:
            self.cur = None
            self.select_tab(self.tabs[min(i, len(self.tabs) - 1)])
        else:
            self.repack_tabs()

    def close_tab(self, t=None):
        t = t or self.cur
        if t is None:
            return
        if len(self.tabs) == 1:
            self.on_quit()
            return
        self.release_tab(t)

    def close_window(self):
        if self in WINDOWS:
            WINDOWS.remove(self)
        ED.detach(self)
        try:
            self.destroy()
        except tk.TclError:
            pass
        if not WINDOWS and ROOT is not None:
            ROOT.quit()

    def state(self):
        idx = self.tabs.index(self.cur) if self.cur in self.tabs else 0
        return {"tabs": [t.path for t in self.tabs], "active": idx, "expanded": self.tree_open_paths(),
                "editor": {"view": self.view_mode, "dock": self.dock, "size": self.ed_size}, "tree_on": self.tree_on,
                "side_pinned": self.side_pinned, "side_w": self.side_w}

    def on_quit(self, _ev=None):
        """Closing a window: the session keeps the other open windows (or this one if it is the last)."""
        others = [w.state() for w in WINDOWS if w is not self]
        save_session(others or ([self.state()] if self.tabs else []))
        if len(WINDOWS) == 1:
            ED.write_session()
        ED.detach(self)
        self.close_window()

    def tab_press(self, t, ev):
        self._tdrag = {"tab": t, "x": ev.x_root, "y": ev.y_root, "on": False}
        if t is not self.cur:
            self.select_tab(t)

    def tab_motion(self, t, ev):
        d = self._tdrag
        if not d or d["tab"] is not t:
            return
        if not d["on"]:
            if abs(ev.x_root - d["x"]) + abs(ev.y_root - d["y"]) < 6:
                return
            d["on"] = True
        left, w = self.tabbar.winfo_rootx(), self.tabbar.winfo_width()
        if left - 12 <= ev.x_root <= left + w + 12:
            self.tab_reorder(t, ev.y_root)

    def tab_reorder(self, t, y_root):
        others = [o for o in self.tabs if o is not t]
        idx = sum(1 for o in others if y_root > o.label.winfo_rooty() + o.label.winfo_height() // 2)
        if idx != self.tabs.index(t):
            self.tabs.remove(t)
            self.tabs.insert(idx, t)
            self.repack_tabs()

    def tab_release(self, t, ev):
        d = self._tdrag
        self._tdrag = None
        if not d or d["tab"] is not t or not d["on"]:
            return
        target = window_at(ev.x_root, ev.y_root)
        if target is self:
            return                       # reordered in place, or dropped on this window's body
        if target is not None:
            target.adopt_tab(t, ev.y_root)
        else:
            self.spawn_window(t, ev.x_root, ev.y_root)
        self.release_tab(t)              # emptied windows close themselves

    def adopt_tab(self, src, y_root):
        """Receive a tab dragged in from another window, placed where it was dropped."""
        at = sum(1 for o in self.tabs if y_root > o.label.winfo_rooty() + o.label.winfo_height() // 2)
        t = self.new_tab(src.path, switch=True, hist=src.history, hidx=src.hidx, at=at)
        try:
            self.deiconify()
            self.lift()
        except tk.TclError:
            pass
        return t

    def spawn_window(self, src, x, y):
        """A tab dropped outside every window opens in a new window at the drop point."""
        w = App(start=src.path, pos=(x - 60, y - 12))
        first = w.tabs[0]
        first.history = list(src.history)
        first.hidx = src.hidx
        return w

    def tab_menu(self, t, ev):
        m = self.mkmenu()
        m.add_command(label="Font color...", command=lambda: self.pick_item_color([t.path]))
        m.add_cascade(label="Font", menu=self.font_menu(m, [t.path]))
        m.add_separator()
        m.add_command(label="Close tab", command=lambda: self.close_tab(t))
        self.run_menu(m, ev)

    def tab_ui(self, t):
        self.paint_tabs()
        if t is self.cur:
            self.show_addr()
            self.title((t.path or "This PC") + ">")
            self.set_search_text(t.filter)
            self.tree_reveal(t.path)
            self.update_status()

    # ---- item font and color (one tab, one tree item, or one list row at a time)
    def font_menu(self, parent, paths):
        sub = self.mkmenu(parent)
        sub.add_command(label="Default", command=lambda: self.set_item_style(paths, font=None))
        sub.add_separator()
        fams = set(tkfont.families())
        for f in FONT_CHOICES:
            if f in fams:
                sub.add_command(label=f, command=lambda f=f: self.set_item_style(paths, font=f))
        return sub

    def pick_item_color(self, paths):
        key = norm(paths[0]) if paths else ""
        cur = ITEM_STYLE.get(key, {}).get("fg") or FG
        res = choose_color(self, "Font color", cur)
        if res:
            self.set_item_style(paths, fg=valid_hex(res))

    def set_item_style(self, paths, **kw):
        """Set (value) or clear (None) one property of the given items, then repaint every window."""
        for p in paths:
            key = norm(p)
            if not key:
                continue
            st = dict(ITEM_STYLE.get(key, {}))
            for k, v in kw.items():
                if v:
                    st[k] = v
                else:
                    st.pop(k, None)
            if st:
                ITEM_STYLE[key] = st
            else:
                ITEM_STYLE.pop(key, None)
        save_item_style()
        for w in list(WINDOWS):
            w.restyle()

    def restyle(self):
        self.paint_tabs()
        for t in self.tabs:
            t.render()

        def walk(parent):
            for iid in self.tv.get_children(parent):
                p = self.tpath.get(iid)
                if p and p not in (PIN_MARK, NET_MARK, RECENT_MARK):
                    self.tv.item(iid, tags=item_tag(self.tv, p))
                walk(iid)

        walk("")
        self.tpainted.clear()
        self.paint_tree_sel(full=True)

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
            if os.path.isdir(txt) or is_server_root(txt):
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
            if t and t.path and not is_server_root(t.path) and t.results is None and t.editing is None and not t.dragging:
                if os.stat(t.path).st_mtime_ns != t.mtime:
                    t.refresh()
        except OSError:
            if t:
                t.refresh()
        self.after(1500, self.poll)

    def refresh_all(self):
        for t in self.tabs:
            t.refresh()
        self.refresh_pins()

    def refresh_everywhere(self):
        for w in list(WINDOWS):
            w.refresh_all()

    # ---- remember tabs and tree
    def tree_open_paths(self):
        out = []

        def walk(parent):
            for iid in self.tv.get_children(parent):
                if self._is_open(iid):
                    p = self.tpath.get(iid, "")
                    if p and p not in (PIN_MARK, NET_MARK, RECENT_MARK):
                        out.append(p)
                walk(iid)

        walk("")
        return out

    def restore_tree(self, paths):
        want = {norm(p) for p in paths if isinstance(p, str) and p}
        if not want:
            return

        def walk(parent):
            for iid in list(self.tv.get_children(parent)):
                p = self.tpath.get(iid, "")
                if p and norm(p) in want:
                    self.tree_expand(iid)
                    self.tv.item(iid, open=True)
                walk(iid)

        walk("")

    # ---- columns
    def column_menu(self, ev):
        m = self.mkmenu()
        for c in Tab.COLS:
            var = tk.BooleanVar(value=c in VISIBLE_COLS)
            m.add_checkbutton(label=Tab.LABELS[c], variable=var,
                              command=lambda c=c, v=var: self.set_column(c, v.get()),
                              state="disabled" if c == "name" else "normal")
        self.run_menu(m, ev)

    def set_column(self, c, on):
        global VISIBLE_COLS
        cols = [x for x in Tab.COLS if (on if x == c else x in VISIBLE_COLS)]
        if "name" not in cols:
            cols.insert(0, "name")
        VISIBLE_COLS = cols
        for w in list(WINDOWS):
            for t in w.tabs:
                t.lv.configure(displaycolumns=tuple(cols))
        save_colors()
        self.msg("columns: " + ", ".join(Tab.LABELS[x] for x in cols))

    # ---- preview pane
    def build_preview(self, parent):
        self.pv_frame = tk.Frame(parent, bg=BG)
        self.pv_title = tk.Label(self.pv_frame, text="", bg=BG, fg=FG, anchor="w", font=self.font)
        self.pv_title.pack(fill="x", padx=6, pady=(1, 0))
        self.pv_text = tk.Text(self.pv_frame, bg=BG, fg=FG, insertbackground=FG, relief="flat", bd=0,
                               highlightthickness=0, font=self.font, wrap="none", padx=6, pady=1,
                               selectbackground=XSEL_BG, selectforeground=XSEL_FG,
                               inactiveselectbackground=XSEL_BG)
        self.pv_img = tk.Label(self.pv_frame, bg=BG)

    def _show_pane(self, which):
        for w in (self.pv_text, self.pv_img):
            w.pack_forget()
        which.pack(fill="both", expand=True)

    def show_text(self, text):
        self._show_pane(self.pv_text)
        self.pv_text.config(state="normal")
        self.pv_text.delete("1.0", "end")
        self.pv_text.insert("1.0", text)
        self.pv_text.config(state="disabled")

    def show_textfile(self, path, size):
        try:
            with open(path, "rb") as f:
                data = f.read(PREVIEW_BYTES)
        except OSError as ex:
            self.show_text(f"Cannot read file: {ex}")
            return
        more = "\n\n... (first 64 KB only)" if size > PREVIEW_BYTES else ""
        self.show_text(data.decode("utf-8", errors="replace") + more)

    def show_image(self, path):
        maxw = max(200, self.pv_frame.winfo_width() - 16)
        maxh = max(200, self.pv_frame.winfo_height() - 40)
        photo = None
        try:
            photo = tk.PhotoImage(file=path)
            k = max(1, math.ceil(max(photo.width() / maxw, photo.height() / maxh)))
            if k > 1:
                photo = photo.subsample(k)
        except tk.TclError:
            try:
                from PIL import Image, ImageTk
                im = Image.open(path)
                im.thumbnail((maxw, maxh))
                photo = ImageTk.PhotoImage(im)
            except Exception:  # noqa: BLE001
                self.show_text("This image type needs Pillow for preview:  pip install pillow")
                return
        self.pv_photo = photo
        self._show_pane(self.pv_img)
        self.pv_img.config(image=photo)

    def update_preview(self):
        if not self.preview_on or self.cur is None:
            return
        ents = self.cur.selected()
        if not ents:
            self.pv_title.config(text="")
            self.show_text("Select a file to preview.")
            return
        if len(ents) > 1:
            self.pv_title.config(text="")
            self.show_text(f"{len(ents)} items selected.")
            return
        e = ents[0]
        self.pv_title.config(text=e.name)
        if e.is_dir:
            self.show_text(f"Folder\nModified: {fmt_time(e.mtime, True)}")
            return
        ext = os.path.splitext(e.name)[1].lower()
        if ext in PREVIEW_IMG_EXT:
            self.show_image(e.path)
        elif ext in PREVIEW_TEXT_EXT:
            self.show_textfile(e.path, e.size)
        else:
            self.show_text(f"{e.type}\nSize: {fmt_big(e.size)}\nModified: {fmt_time(e.mtime, True)}\n\n"
                           "No preview for this file type.")

    def toggle_preview(self):
        self.preview_on = not self.preview_on
        if self.preview_on:
            self.pw.add(self.pv_frame, minsize=160, width=340)
            self.update_preview()
        else:
            self.pw.forget(self.pv_frame)
        self.msg("preview " + ("on" if self.preview_on else "off"))

    def on_selection(self, t):
        if t is self.cur:
            self.update_status()
            self.update_preview()

    # ---- open with
    def open_with_dialog(self, paths):
        """Windows "How do you want to open this?" dialog: any installed program."""
        for p in paths:
            try:
                subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", p])
            except OSError as ex:
                self.msg(f"ERROR: {ex}")

    def open_with_app(self, exe, paths):
        try:
            subprocess.Popen([exe, *paths])
        except OSError as ex:
            self.msg(f"ERROR: {ex}")
            return
        self.apps = ([exe] + [a for a in self.apps if norm(a) != norm(exe)])[:8]
        save_openwith(self.apps)

    def choose_app(self, paths):
        exe = filedialog.askopenfilename(title="Open with program",
                                         filetypes=[("Programs", "*.exe"), ("All files", "*.*")])
        if exe:
            self.open_with_app(exe, paths)

    # ---- file operations
    def open_in_editor(self, path, side=None):
        if side is not None:
            self.set_dock(side)
        if self.view_mode == "explorer":
            self.set_view("both")
        pane = self.pane
        doc = Document(path)
        doc.load()
        first = pane.docs[0] if pane.docs else None
        if first is not None and len(pane.docs) == 1 and first.path is None \
                and not first.modified and not first.text.strip():
            pane.remove_doc(first)
        pane.add_doc(doc)
        ED._remember(path)
        ED.set_current(pane)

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

    def set_clip_paths(self, mode, paths):
        if not paths:
            return
        SHARED["clip"] = {"mode": mode, "paths": list(paths)}
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(paths))
        except tk.TclError:
            pass
        self.msg(f"{'moved' if mode == 'cut' else 'copied'} to clip: {len(paths)} item(s)")

    def set_clip(self, mode):
        t = self.cur
        ents = t.selected()
        if not t.path or not ents:
            return
        self.set_clip_paths(mode, [e.path for e in ents])

    def copy_paths(self, paths):
        if paths:
            self.clipboard_clear()
            self.clipboard_append("\n".join(paths))
            self.msg("path copied")

    def copy_path(self):
        t = self.cur
        ents = t.selected()
        paths = [e.path for e in ents] if ents else ([t.path] if t.path else [])
        self.copy_paths(paths)

    def move_to(self, paths):
        dest = filedialog.askdirectory(parent=self, title="Move to",
                                       initialdir=(self.cur.path if self.cur and self.cur.path else None))
        if dest:
            self.transfer(paths, os.path.normpath(dest), "cut")

    def paste(self):
        clip = SHARED["clip"]
        if clip and self.cur and self.cur.path:
            self.transfer(list(clip["paths"]), self.cur.path, clip["mode"])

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
                SHARED["undo"].append(("move" if mode == "cut" else "copy", pairs))
            clip = SHARED["clip"]
            if mode == "cut" and clip and clip["mode"] == "cut":
                SHARED["clip"] = None
            for w in list(WINDOWS):
                for t in w.tabs:
                    t.pending |= {norm(d) for _, d in pairs}
            self.refresh_everywhere()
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
            self.refresh_everywhere()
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
        SHARED["undo"].append(("rename", (dst, e.path)))
        for w in list(WINDOWS):
            for t in w.tabs:
                t.pending.add(norm(dst))
        self.refresh_everywhere()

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
        SHARED["undo"].append(("new", [p]))
        t.pending = {norm(p)}
        t.refresh()
        t.lv.focus_set()
        self.after(60, t.rename_start)

    def undo_last(self):
        if not SHARED["undo"]:
            self.msg("nothing to undo")
            return
        kind, data = SHARED["undo"].pop()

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
            self.refresh_everywhere()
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

    # ---- drag and drop (internal)
    def drop_target(self, xr, yr):
        """Folder under the pointer: a folder row, a tab's folder, or a tab label (any window)."""
        try:
            w = self.winfo_containing(xr, yr)
        except (tk.TclError, KeyError):
            return None
        app = app_of(w)
        if app is None:
            return None
        for t in app.tabs:
            if w is t.label:
                return t.path or None
            if w is t.lv:
                iid = w.identify_row(yr - w.winfo_rooty())
                if iid and int(iid) < len(t.view):
                    e = t.view[int(iid)]
                    if e.is_dir:
                        return e.path
                return t.path or None
            if str(w).startswith(str(t.frame)):
                return t.path or None
        if w is app.tv:
            iid = w.identify_row(yr - w.winfo_rooty())
            p = app.tpath.get(iid)
            return p if (p and p not in (PIN_MARK, NET_MARK, RECENT_MARK) and os.path.isdir(p)) else None
        if w is app.tabbar and app.cur:
            return app.cur.path or None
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

    # ---- context menu for the file list
    def popup(self, t, ev):
        ents = t.selected()
        m = self.mkmenu()
        if ents:
            paths = [e.path for e in ents if e.path]
            m.add_command(label="Open", command=lambda: t.open_entries(ents), accelerator="Enter")
            if any(not e.is_dir for e in ents):
                m.add_command(label="Open in editor", command=lambda: t.open_entries(ents, editor=True))
            files = [e.path for e in ents if not e.is_dir]
            if files:
                sub = self.mkmenu(m)
                for exe in self.apps:
                    sub.add_command(label=os.path.basename(exe),
                                    command=lambda x=exe: self.open_with_app(x, files))
                if self.apps:
                    sub.add_separator()
                sub.add_command(label="Choose app...", command=lambda: self.choose_app(files))
                sub.add_command(label="Windows dialog...", command=lambda: self.open_with_dialog(files))
                m.add_cascade(label="Open with", menu=sub)
            if len(ents) == 1 and ents[0].is_dir:
                m.add_command(label="Open in new tab", command=lambda: self.new_tab(ents[0].path))
                if t.path:
                    m.add_command(label="Open cmd here", command=lambda: self.open_cmd(ents[0].path))
            if t.path:
                m.add_separator()
                m.add_command(label="Move", command=lambda: self.set_clip_paths("cut", paths), accelerator="Ctrl+X")
                m.add_command(label="Copy", command=lambda: self.set_clip_paths("copy", paths), accelerator="Ctrl+C")
                m.add_command(label="Copy as path", command=lambda: self.copy_paths(paths),
                              accelerator="Ctrl+Shift+C")
                m.add_command(label="Move to...", command=lambda: self.move_to(paths))
                clip = SHARED["clip"]
                if clip and ents[0].is_dir and len(ents) == 1:
                    m.add_command(label="Paste into", command=lambda: self.transfer(
                        list(clip["paths"]), ents[0].path, clip["mode"]))
                m.add_separator()
                if len(ents) == 1:
                    m.add_command(label="Rename", command=self.rename, accelerator="F2")
                m.add_command(label="Delete", command=self.delete, accelerator="Del")
                m.add_command(label="Delete permanently", command=lambda: self.delete(True),
                              accelerator="Shift+Del")
            m.add_separator()
            pinned = {norm(p) for p in PINS}
            if all(norm(e.path) in pinned for e in ents):
                m.add_command(label="Remove from Quick access", command=lambda: self.toggle_pin(ents))
            else:
                m.add_command(label="Add to Quick access", command=lambda: self.toggle_pin(ents))
            m.add_separator()
            m.add_command(label="Font color...", command=lambda: self.pick_item_color(paths))
            m.add_cascade(label="Font", menu=self.font_menu(m, paths))
            m.add_separator()
            m.add_command(label="Properties", command=lambda: self.properties(ents), accelerator="Alt+Enter")
        else:
            if t.path:
                m.add_command(label="New folder", command=lambda: self.new_item("dir"), accelerator="Ctrl+Shift+N")
                m.add_command(label="New file", command=lambda: self.new_item("file"))
                if SHARED["clip"]:
                    m.add_command(label="Paste", command=self.paste, accelerator="Ctrl+V")
                m.add_separator()
                m.add_command(label="Open cmd here", command=lambda: self.open_cmd(t.path))
            if t.path:
                if norm(t.path) in {norm(p) for p in PINS}:
                    m.add_command(label="Remove this folder from Quick access",
                                  command=lambda: self.toggle_pin([Entry(t.path)]))
                else:
                    m.add_command(label="Add this folder to Quick access",
                                  command=lambda: self.toggle_pin([Entry(t.path)]))
            m.add_command(label="Refresh", command=t.refresh, accelerator="F5")
            m.add_command(label="Show hidden: " + ("off" if self.show_hidden else "on"),
                          command=self.toggle_hidden, accelerator="Ctrl+H")
            if t.path:
                m.add_separator()
                m.add_command(label="Properties", command=lambda: self.properties(None), accelerator="Alt+Enter")
        self.run_menu(m, ev)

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
                     wrap="none", padx=8, pady=2, selectbackground=SEL, selectforeground=SELTXT)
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

    # ---- keyboard (bound on this window only)
    def keys(self):
        def B(seq, fn, entry_ok=False):
            def h(_ev):
                try:
                    f = self.focus_get()
                except Exception:  # noqa: BLE001
                    f = None
                self._alt["other"] = True
                if isinstance(f, tk.Text) or (not entry_ok and (isinstance(f, tk.Entry) or f is self.tv)):
                    return None
                fn()
                return "break"
            self.bind(seq, h)

        self.alt_keys()

        self.bind("<Control-0>", ctrl_zero)
        self.bind("<Control-b>", lambda e: (self.toggle_side_pin(), "break")[1])
        self.bind("<Control-B>", lambda e: (self.toggle_side_pin(), "break")[1])
        B("<Control-c>", lambda: self.set_clip("copy"))
        B("<Control-x>", lambda: self.set_clip("cut"))
        B("<Control-v>", self.paste)
        B("<Control-a>", self.select_all)
        B("<Control-r>", lambda: self.cur.refresh())
        B("<Control-z>", self.undo_last)
        B("<F2>", self.rename)
        B("<Delete>", self.delete)
        B("<Shift-Delete>", lambda: self.delete(True))
        B("<Control-Shift-N>", lambda: self.new_item("dir"))
        B("<Control-Shift-P>", self.toggle_preview)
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

    # ---- Alt key letters on the toolbar (Word style)
    def alt_keys(self):
        """Press and release Alt alone: a letter shows at the bottom right of each toolbar button.
        The next letter runs that button. Alt again, Esc, a click or any other key hides the letters.
        Holding Alt and pressing the letter (for example Alt+C) also runs the button.
        Alt+Left, Alt+Right, Alt+Up, Alt+D and Alt+Enter keep their own jobs."""
        self._alt = {"down": False, "other": False, "on": False, "tips": [], "focus": None}
        self._alt_font = tkfont.Font(family=TREE_FONT.actual("family"), size=7, weight="bold")
        for side in ("L", "R"):
            self.bind(f"<KeyPress-Alt_{side}>", self.alt_down)
            self.bind(f"<KeyRelease-Alt_{side}>", self.alt_up)
        self.bind("<KeyPress>", self.alt_mark, add="+")
        self.bind("<ButtonPress>", lambda e: self.alt_hide(), add="+")
        self.toolbar.bind("<KeyPress>", self.alt_key)
        self.toolbar.bind("<FocusOut>", lambda e: self.alt_hide(restore=False))
        for key, btn in self.alt_btns:
            for k in (key.lower(), key):
                self.bind(f"<Alt-KeyPress-{k}>", lambda e, b=btn: self.alt_held(b))

    def alt_down(self, _ev=None):
        if not self._alt["down"]:          # ignore auto-repeat while Alt is held
            self._alt["down"] = True
            self._alt["other"] = False

    def alt_mark(self, ev):
        """Any other key while Alt is held means Alt was part of a shortcut, not a tap."""
        if self._alt["down"] and not ev.keysym.startswith("Alt"):
            self._alt["other"] = True

    def alt_up(self, _ev=None):
        tap = self._alt["down"] and not self._alt["other"]
        self._alt["down"] = False
        if self._alt["on"]:
            self.alt_hide()
        elif tap:
            self.alt_show()

    def alt_held(self, btn):
        self._alt["other"] = True
        self.alt_hide()
        btn.invoke()
        return "break"

    def alt_show(self):
        return                      # Alt-letter hints removed; the menus carry the shortcuts
        self._alt["on"] = True
        self._alt_font.configure(family=TREE_FONT.actual("family"), size=max(6, TREE_SIZE - 3))
        for key, btn in self.alt_btns:
            lbl = tk.Label(self.toolbar, text=key, bg=SEL, fg=SELTXT, font=self._alt_font,
                           bd=0, padx=1, pady=0, highlightthickness=0)
            try:
                lbl.place(in_=btn, relx=1.0, rely=1.0, x=-1, y=-1, anchor="se")
            except tk.TclError:      # button in a hover panel: no hint shown
                lbl.destroy()
                continue
            lbl.lift()
            self._alt["tips"].append(lbl)
        try:
            self._alt["focus"] = self.focus_get()
        except (tk.TclError, KeyError):
            self._alt["focus"] = None
        self.toolbar.focus_set()           # the next key comes here, not to the editor or a field

    def alt_hide(self, restore=True):
        if not self._alt["on"]:
            return
        self._alt["on"] = False
        for lbl in self._alt["tips"]:
            try:
                lbl.destroy()
            except tk.TclError:
                pass
        self._alt["tips"] = []
        prev, self._alt["focus"] = self._alt["focus"], None
        if restore:
            try:
                (prev or (self.cur.lv if self.cur else self)).focus_set()
            except tk.TclError:
                pass

    def alt_key(self, ev):
        """A key while the letters show: run the matching button, or hide the letters."""
        if not self._alt["on"]:
            return None
        ks = ev.keysym
        if ks.startswith(("Alt", "Shift", "Control", "Caps")):
            return None                    # Alt release toggles the letters off in alt_up
        ch = (ev.char or "").upper()
        self.alt_hide()
        for key, btn in self.alt_btns:
            if ch == key:
                btn.invoke()
                break
        return "break"

    def focus_addr(self):
        self.addr.focus_set()
        self.addr.selection_range(0, "end")

    def focus_search(self):
        self.search.focus_set()
        self.search.selection_range(0, "end")


def merged_on(app):
    """True when the editor is docked top or bottom in this explorer window: one shared column."""
    pane = getattr(app, "pane", None)
    return pane is not None and app.view_mode == "both" and app.dock in ("top", "bottom")


def merged_refresh(app):
    """Each section of the shared column opens while the pointer is over it, or while its own pin is on."""
    pane = app.pane
    try:
        w = app.winfo_containing(app.winfo_pointerx(), app.winfo_pointery())
    except (tk.TclError, KeyError):
        w = None
    over_ed = w is not None and under(w, app.ed_section)
    over_exp = w is not None and under(w, app.side) and not over_ed
    app.side_full = SIDE["explorer"] or over_exp
    pane.side_full = SIDE["editor"] or over_ed
    app.side_apply()
    pane.side_apply()


def set_sides_full(value):
    """Expand (True) or collapse (False) the side column in every window at once."""
    for w in list(WINDOWS) + list(ED.windows):
        if w.side_full != value:
            w.side_full = value
            w.side_apply()


def side_kind_at_pointer(default):
    """Which column Ctrl+B acts on: the one under the mouse pointer, else the window's own column."""
    try:
        w = ROOT.winfo_containing(ROOT.winfo_pointerx(), ROOT.winfo_pointery())
    except (tk.TclError, KeyError):
        w = None
    if w is not None:
        for pane in ED.windows:
            if under(w, pane.win):
                return "editor"
        for app in WINDOWS:
            if under(w, app):
                return "explorer"
    return default


def _section_of(w):
    """('editor', pane) or ('explorer', app) for the section that widget w is in, else None."""
    if w is None:
        return None
    for pane in list(ED.windows):
        if under(w, pane.win):
            return ("editor", pane)
    for app in WINDOWS:
        if under(w, app):
            return ("explorer", app)
    return None


def cycle_tabs(event, step):
    """Ctrl+Tab / Ctrl+Shift+Tab: next or previous tab of the section under the mouse pointer,
    else of the section that has the keyboard focus. Wraps around at both ends."""
    try:
        w = ROOT.winfo_containing(ROOT.winfo_pointerx(), ROOT.winfo_pointery())
    except (tk.TclError, KeyError):
        w = None
    sec = _section_of(w)
    if sec is None:
        try:
            sec = _section_of(ROOT.focus_get())
        except (tk.TclError, KeyError):
            sec = None
    if sec is None:
        sec = _section_of(getattr(event, "widget", None))
    if sec is None:
        return "break"
    kind, owner = sec
    if kind == "editor":
        docs = owner.docs
        if len(docs) > 1 and owner.active in docs:
            owner.switch_to(docs[(docs.index(owner.active) + step) % len(docs)])
    else:
        tabs = owner.tabs
        if len(tabs) > 1 and owner.cur in tabs:
            owner.select_tab(tabs[(tabs.index(owner.cur) + step) % len(tabs)])
    return "break"


def bind_tab_cycling(root):
    """Global Ctrl+Tab keys. The Text class binds Ctrl+Tab to move the focus; replace that too."""
    seqs = [("<Control-Tab>", 1), ("<Control-Shift-Tab>", -1)]
    if not NT:
        seqs.append(("<Control-ISO_Left_Tab>", -1))   # X11 sends Shift+Tab as ISO_Left_Tab
    for seq, step in seqs:
        fn = (lambda e, s=step: cycle_tabs(e, s))
        for tag in ("all", "Text", "Entry", "TEntry", "Treeview", "Listbox"):
            try:
                root.bind_class(tag, seq, fn)
            except tk.TclError:
                pass


def toggle_side(kind):
    """Ctrl+B: pin or unpin one column. The other column keeps its own state."""
    SIDE[kind] = not SIDE[kind]
    group = WINDOWS if kind == "explorer" else list(ED.windows)
    for w in group:
        if SIDE[kind]:
            w.side_full = True
        w.side_apply()
    for w in group:
        if not SIDE[kind]:
            w.side_leave()
    if WINDOWS:
        WINDOWS[0].msg(("explorer" if kind == "explorer" else "editor") + " column " + ("kept open" if SIDE[kind] else "auto-hide"))


def _side_back(e):
    app = pointer_app(e)
    if app and app.cur:
        app.cur.up()
    return "break"


def _side_forward(e):
    app = pointer_app(e)
    if app and app.cur:
        app.cur.forward()
    return "break"


UI_TEXT = "#696969"          # menu items and dialog text: fixed, never changed by settings
ED_SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".bw_md_editor_v2.json")
ED_SESSION_FILE = os.path.join(os.path.expanduser("~"), ".bw_md_editor_session.json")

# Monospaced families plus Century Gothic; each variant is (label, Tk family name).
# Only families installed on the machine are offered.
ED_FONT_FAMILIES = {
    "Consolas": [("Regular", "Consolas")],
    "Cascadia Mono": [("Regular", "Cascadia Mono"),
                      ("SemiLight", "Cascadia Mono SemiLight"),
                      ("Light", "Cascadia Mono Light")],
    "JetBrains Mono": [("Thin", "JetBrains Mono Thin"),
                       ("ExtraLight", "JetBrains Mono ExtraLight"),
                       ("Light", "JetBrains Mono Light"),
                       ("Regular", "JetBrains Mono"),
                       ("Medium", "JetBrains Mono Medium")],
    "Fira Code": [("Light", "Fira Code Light"),
                  ("Retina", "Fira Code Retina"),
                  ("Regular", "Fira Code"),
                  ("Medium", "Fira Code Medium")],
    "Source Code Pro": [("ExtraLight", "Source Code Pro ExtraLight"),
                        ("Light", "Source Code Pro Light"),
                        ("Regular", "Source Code Pro")],
    "IBM Plex Mono": [("Light", "IBM Plex Mono Light"),
                      ("Regular", "IBM Plex Mono"),
                      ("Medium", "IBM Plex Mono Medium")],
    "Courier New": [("Regular", "Courier New")],
    "Lucida Console": [("Regular", "Lucida Console")],
    "Century Gothic": [("Regular", "Century Gothic")],
}

ED_FONT_TARGETS = {"body": "Body", "menu": "Menu", "header": "Header",
                "tab": "Tabs", "linenum": "Line numbers", "dlg": "Colors window"}

COLOR_LABELS = {
    "body_bg": "Body: background", "body_fg": "Body: text",
    "body_sel_bg": "Body: highlight", "body_sel_fg": "Body: highlighted text",
    "menu_bg": "Menu: background", "menu_fg": "Menu: text",
    "menu_sel_bg": "Menu: highlight", "menu_sel_fg": "Menu: highlighted text",
    "header_bg": "Header: background", "header_fg": "Header: text",
    "tab_bg": "Tab: background", "tab_fg": "Tab: text",
    "tab_active_bg": "Active tab: background", "tab_active_fg": "Active tab: text",
    "code_bg": "MD view code blocks: background",
    "border": "Border",
    "linenum_bg": "Line numbers: background", "linenum_fg": "Line numbers: text",
}

ED_DEFAULTS = {
    "colors": {
        "body_bg": "#0d0d0d", "body_fg": "#e6e6e6",
        "body_sel_bg": "#808080", "body_sel_fg": "#f2f2f2",
        "menu_bg": "#1c1c1c", "menu_fg": "#e6e6e6",
        "menu_sel_bg": "#3a3a3a", "menu_sel_fg": "#e6e6e6",
        "header_bg": "#000000", "header_fg": "#cfcfcf",
        "tab_bg": "#000000", "tab_fg": "#8c8c8c",
        "tab_active_bg": "#808080", "tab_active_fg": "#f2f2f2",
        "code_bg": "#0d0d0d",
        "border": "#2a2a2a",
        "scroll_bg": "#0d0d0d", "scroll_thumb": "#3a3a3a", "scroll_border": "#0d0d0d",
        "linenum_bg": "#0d0d0d", "linenum_fg": "#5c5c5c",
        "dlg_bg": "#000000", "dlg_fg": "#c8c8c8",
    },
    "fonts": {k: "Consolas" for k in ED_FONT_TARGETS},
    "sizes": {"body": 11, "menu": 10, "header": 10, "tab": 10, "xtab": 10, "linenum": 11, "dlg": 10},
    "word_wrap": True,
    "soft_wrap": False,
    "md_highlight": True,
    "border_px": 1,
    "divider_px": 3,
    "scroll_px": {"explorer": [14, 14], "editor": [14, 14], "md": [14, 14]},
}


def ed_load_settings():
    settings = json.loads(json.dumps(ED_DEFAULTS))
    try:
        with open(ED_SETTINGS_FILE, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        saved_colors = saved.get("colors", {})
        for key in ("colors", "fonts", "sizes"):
            settings[key].update(saved.get(key, {}))
        ed_migrate_colors(settings["colors"], saved_colors)
        settings["word_wrap"] = saved.get("word_wrap", settings["word_wrap"])
        settings["soft_wrap"] = saved.get("soft_wrap", settings["soft_wrap"])
        settings["md_highlight"] = saved.get("md_highlight", settings["md_highlight"])
        settings["border_px"] = int(saved.get("border_px", settings["border_px"]))
        settings["divider_px"] = int(saved.get("divider_px", settings["divider_px"]))
        for area, pair in saved.get("scroll_px", {}).items():
            if area in settings["scroll_px"]:
                settings["scroll_px"][area] = [int(pair[0]), int(pair[1])]
    except (OSError, ValueError):
        pass
    return settings


def _hex_lum(h):
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def ed_migrate_colors(colors, saved):
    """Settings saved before rev15 have no text-selection or menu-highlight colours. Start them from
    what those widgets showed before (active-tab colours; menu text fixed gray), unless that colour
    matches the background behind it, which made the highlight invisible."""
    if not saved:
        return
    d = ED_DEFAULTS["colors"]
    if "body_sel_bg" not in saved:
        old = saved.get("tab_active_bg", d["tab_active_bg"])
        visible = old.lower() != colors["body_bg"].lower()
        colors["body_sel_bg"] = old if visible else d["body_sel_bg"]
        colors["body_sel_fg"] = colors["body_fg"] if visible else d["body_sel_fg"]
    if "menu_sel_bg" not in saved:
        old = saved.get("tab_active_bg", d["tab_active_bg"])
        visible = old.lower() != colors["menu_bg"].lower()
        colors["menu_sel_bg"] = old if visible else d["menu_sel_bg"]
        colors["menu_sel_fg"] = UI_TEXT if visible else d["menu_sel_fg"]
        colors["menu_fg"] = UI_TEXT       # the menu text was fixed gray before; keep its look
    if "code_bg" not in saved:
        # Before rev17 the MD view's code blocks borrowed the active-tab background, and the active
        # tab's colours were almost the same as the other tabs' (no visible highlight). Keep the code
        # look; give the active tab the highlight colours if its old ones could not be told apart.
        old = saved.get("tab_active_bg", "#0d0d0d")
        colors["code_bg"] = old
        try:
            faint = abs(_hex_lum(old) - _hex_lum(colors["tab_bg"])) < 40
        except (ValueError, IndexError):
            faint = True
        if faint:
            colors["tab_active_bg"] = d["tab_active_bg"]
            colors["tab_active_fg"] = d["tab_active_fg"]


def ed_save_settings(settings):
    try:
        with open(ED_SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(settings, fh, indent=2)
    except OSError:
        pass


def colorref(hexc):
    """'#rrggbb' to the 0x00BBGGRR integer that Windows DWM expects."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return r | (g << 8) | (b << 16)


def ed_dark_titlebar(win, caption, text):
    """Windows 11 title bar colours, same DWM calls as cmdexplorer.py."""
    if os.name != "nt":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())

        def dwm(attr, value):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
        dwm(20, 1)                      # immersive dark mode
        dwm(35, colorref(caption))      # caption colour
        dwm(36, colorref(text))         # caption text colour
        dwm(34, colorref(caption))      # window border
    except Exception:  # noqa: BLE001
        pass


def ed_installed_families(root):
    """Return {family: [(label, tk_name), ...]} for fonts present on this PC."""
    present = set(tkfont.families(root))
    result = {}
    for family, variants in ED_FONT_FAMILIES.items():
        ok = [(label, name) for label, name in variants if name in present]
        if ok:
            result[family] = ok
    if not result:
        result["Courier"] = [("Regular", "Courier")]
    return result


def normalize_hex(text):
    """Return '#rrggbb' for a 6-digit hex code (with or without '#'), else None."""
    t = text.strip().lstrip("#")
    if len(t) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in t):
        return "#" + t.lower()
    return None


EXPLORER_DEFAULTS = {"FG": "#c8c8c8", "BG": "#000000", "SEL": "#808080", "SELTXT": "#f2f2f2",
                     "TAB_BG": "#000000", "TAB_FG": "#c8c8c8", "ACT_BG": "#808080", "ACT_FG": "#f2f2f2",
                     "TREE_FG": "#c8c8c8", "SCROLL_BD": "#3a3a3a", "SCROLL_BG": "#000000", "SCROLL_EDGE": "#000000",
                     "SPLIT_BG": "#2a2a2a", "XSEL_BG": "#808080", "XSEL_FG": "#f2f2f2",
                     "TSEL_BG": "#808080", "TSEL_FG": "#f2f2f2", "MENU_FG": "#c8c8c8"}

# One row per element in the colour dialog:
# (label, font colour, highlighted font colour, highlight colour, background colour, font target).
# A colour slot is ("x", key) for an explorer colour or ("e", key) for an editor colour; None = not used.
# Explorer and Editor follow the same order: text, side column, tabs, menus, header, divider/border,
# scroll bars. "Highlighted" = selected files and folders, selected text, the active tab, or the menu
# item under the pointer.
ROWS = [("Explorer: text", ("x", "FG"), ("x", "XSEL_FG"), ("x", "XSEL_BG"), ("x", "BG"), ("x", "xp")),
        ("Explorer: folder pane", ("x", "TREE_FG"), ("x", "TSEL_FG"), ("x", "TSEL_BG"), None, None),
        ("Explorer: tabs", ("x", "TAB_FG"), ("x", "ACT_FG"), ("x", "ACT_BG"), ("x", "TAB_BG"), None),
        ("Explorer: menus", ("x", "MENU_FG"), ("x", "SELTXT"), ("x", "SEL"), None, None),
        ("Explorer: dividers", None, None, None, ("x", "SPLIT_BG"), None),
        ("Explorer: scrollbar background", None, None, None, ("x", "SCROLL_BG"), None),
        ("Explorer: scrollbar thumb", None, None, None, ("x", "SCROLL_BD"), None),
        ("Explorer: scrollbar border", None, None, None, ("x", "SCROLL_EDGE"), None),
        ("Editor: text", ("e", "body_fg"), ("e", "body_sel_fg"), ("e", "body_sel_bg"), ("e", "body_bg"), ("e", "body")),
        ("Editor: line numbers", ("e", "linenum_fg"), None, None, ("e", "linenum_bg"), ("e", "linenum")),
        ("Editor: tabs", ("e", "tab_fg"), ("e", "tab_active_fg"), ("e", "tab_active_bg"), ("e", "tab_bg"), ("e", "tab")),
        ("Editor: menu", ("e", "menu_fg"), ("e", "menu_sel_fg"), ("e", "menu_sel_bg"), ("e", "menu_bg"), ("e", "menu")),
        ("Editor: header", ("e", "header_fg"), None, None, ("e", "header_bg"), ("e", "header")),
        ("Editor: MD view code blocks", None, None, None, ("e", "code_bg"), None),
        ("Editor: border", None, None, None, ("e", "border"), None),
        ("Editor: scrollbar background", None, None, None, ("e", "scroll_bg"), None),
        ("Editor: scrollbar thumb", None, None, None, ("e", "scroll_thumb"), None),
        ("Editor: scrollbar border", None, None, None, ("e", "scroll_border"), None),
        ("Colours window: text", ("e", "dlg_fg"), None, None, None, None),
        ("Colours window: background", None, None, None, ("e", "dlg_bg"), None),
        ("Colours window: font", None, None, None, None, ("e", "dlg"))]
ROW_ALIASES = {"body": "Editor: text"}     # element names other code passes in
THICK_ROWS = {"Explorer: dividers": "div", "Editor: border": "px"}   # rows with a thickness field


def ed_read_session():
    """Editor documents saved at last exit, or None."""
    try:
        with open(ED_SESSION_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def apply_explorer_palette(new):
    """Set the explorer colours and repaint its widgets. Editor panes are left alone."""
    global BG, FG, SEL, SELTXT, TAB_BG, TAB_FG, ACT_BG, ACT_FG, TREE_FG, SCROLL_BD, SCROLL_BG, SCROLL_EDGE, SPLIT_BG
    global XSEL_BG, XSEL_FG, TSEL_BG, TSEL_FG, MENU_FG
    old_bg, old_fg, old_sel, old_txt = BG, FG, SEL, SELTXT
    XSEL_BG, XSEL_FG, TSEL_BG, TSEL_FG = new["XSEL_BG"], new["XSEL_FG"], new["TSEL_BG"], new["TSEL_FG"]
    MENU_FG = new["MENU_FG"]
    BG, FG, SEL, SELTXT = new["BG"], new["FG"], new["SEL"], new["SELTXT"]
    TAB_BG, TAB_FG, ACT_BG, ACT_FG = new["TAB_BG"], new["TAB_FG"], new["ACT_BG"], new["ACT_FG"]
    TREE_FG = new["TREE_FG"]
    SCROLL_BD = new["SCROLL_BD"]
    SCROLL_BG = new["SCROLL_BG"]
    SCROLL_EDGE = new["SCROLL_EDGE"]
    SPLIT_BG = new["SPLIT_BG"]
    pairs = (("bg", old_bg, BG), ("background", old_bg, BG), ("highlightbackground", old_bg, BG),
             ("fg", old_fg, FG), ("foreground", old_fg, FG), ("insertbackground", old_fg, FG),
             ("selectbackground", old_sel, SEL), ("activebackground", old_sel, SEL),
             ("selectforeground", old_txt, SELTXT), ("activeforeground", old_txt, SELTXT))
    for win in list(WINDOWS):
        skip = str(win.pane.win)
        stack = [win]
        while stack:
            w = stack.pop()
            name = str(w)
            if name == skip or name.startswith(skip + "."):
                continue
            stack.extend(w.winfo_children())
            for opt, was, now in pairs:
                try:
                    if str(w.cget(opt)).lower() == was.lower():
                        w.configure(**{opt: now})
                except tk.TclError:
                    pass
        win.paint_tabs()
        win.pw.configure(bg=SPLIT_BG, sashwidth=SPLIT_PX)
        if getattr(win, "splitter", None) is not None:
            win.splitter.configure(bg=SPLIT_BG, width=SPLIT_PX, height=SPLIT_PX)
    style_all()
    for w in list(WINDOWS):
        for t in w.tabs:
            t.paint_sel(full=True)
            t.vs.draw()
            t.hs.draw()
        w.tvs.draw()
        w.tvh.draw()
        w.paint_tree_sel(full=True)
        if getattr(w, "pv_text", None) is not None:
            w.pv_text.configure(selectbackground=XSEL_BG, selectforeground=XSEL_FG, inactiveselectbackground=XSEL_BG)


MAG_N = 15                 # magnifier grid: cells per side (odd)
MAG_HALF = MAG_N // 2
MAG_CELL = 12              # pixels per cell on screen
MAG_SIZE = MAG_N * MAG_CELL
ARROW_STEPS = {0x25: (-1, 0), 0x26: (0, -1), 0x27: (1, 0), 0x28: (0, 1)}  # left, up, right, down


def cursor_xy():
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def pixel_grid(cx, cy):
    """MAG_N x MAG_N grid of '#rrggbb' screen pixels centred on (cx, cy); None where unreadable."""
    dc = ctypes.windll.user32.GetDC(0)
    grid = []
    try:
        for j in range(-MAG_HALF, MAG_HALF + 1):
            row = []
            for i in range(-MAG_HALF, MAG_HALF + 1):
                c = ctypes.windll.gdi32.GetPixel(dc, cx + i, cy + j)
                row.append(None if c == 0xFFFFFFFF else
                           "#%02x%02x%02x" % (c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF))
            grid.append(row)
    finally:
        ctypes.windll.user32.ReleaseDC(0, dc)
    return grid


def screen_pixel_at_cursor():
    """'#rrggbb' of the screen pixel under the pointer (Windows only), else None."""
    if not NT:
        return None
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    dc = ctypes.windll.user32.GetDC(0)
    try:
        c = ctypes.windll.gdi32.GetPixel(dc, pt.x, pt.y)
    finally:
        ctypes.windll.user32.ReleaseDC(0, dc)
    if c == 0xFFFFFFFF:
        return None
    return "#%02x%02x%02x" % (c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF)


def key_down(vk):
    return NT and bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def choose_color(owner, title, current):
    """Colour chooser with a hex field, a palette button and a screen picker.
    Returns '#rrggbb', or None when cancelled."""
    result = {"v": None}
    cur = normalize_hex(current) or "#000000"
    hexvar = tk.StringVar(value=cur)
    bg = ED.color("menu_bg")
    win = tk.Toplevel(owner)
    win.title(title)
    win.configure(bg=bg)
    win.transient(owner)
    win.resizable(False, False)
    win.after(300, lambda: ed_dark_titlebar(win, ED.color("header_bg"), ED.color("header_fg")))
    box = tk.Frame(win, bg=bg)
    box.pack(padx=14, pady=12)
    swatch = tk.Label(box, width=6, bg=cur, relief="solid", bd=1)
    swatch.grid(row=0, column=0, rowspan=2, padx=(0, 12), sticky="ns")
    tk.Label(box, text="hex", bg=bg, fg=UI_TEXT).grid(row=0, column=1, sticky="w")
    entry = tk.Entry(box, textvariable=hexvar, width=10, bg=ED.color("body_bg"), fg=ED.color("body_fg"),
                     insertbackground=ED.color("body_fg"), bd=0, highlightthickness=1,
                     highlightbackground=ED.color("border"), highlightcolor=ED.color("border"))
    entry.grid(row=0, column=2, padx=6)

    def sync(*_):
        v = normalize_hex(hexvar.get())
        if v:
            swatch.config(bg=v)

    hexvar.trace_add("write", sync)

    def palette():
        res = colorchooser.askcolor(color=normalize_hex(hexvar.get()) or cur, parent=win)
        if res and res[1]:
            hexvar.set(normalize_hex(res[1]) or cur)

    st = {"on": False, "prev": False, "mag": None, "keys": {}}

    def stop():
        st["on"] = False
        if st["mag"] is not None:
            st["mag"]["win"].destroy()
            st["mag"] = None
        screen_btn.config(state="normal" if NT else "disabled")

    def build_mag():
        mag = tk.Toplevel(win)
        mag.overrideredirect(True)
        mag.configure(bg="#000000")
        canvas = tk.Canvas(mag, width=MAG_SIZE, height=MAG_SIZE, bg="#000000", highlightthickness=0)
        canvas.pack()
        cells = [[canvas.create_rectangle(i * MAG_CELL, j * MAG_CELL, (i + 1) * MAG_CELL, (j + 1) * MAG_CELL,
                                          outline="", fill="#000000")
                  for i in range(MAG_N)] for j in range(MAG_N)]
        c0 = MAG_HALF * MAG_CELL
        canvas.create_rectangle(c0, c0, c0 + MAG_CELL, c0 + MAG_CELL, outline="#ffffff", width=2)
        row = tk.Frame(mag, bg="#1e1e1e")
        row.pack(fill="x")
        sw = tk.Label(row, width=4, bg="#000000", relief="solid", bd=1)
        sw.pack(side="left", padx=8, pady=6)
        info = tk.Label(row, text="", justify="left", anchor="w", bg="#1e1e1e", fg="#e0e0e0", font=TREE_FONT)
        info.pack(side="left", padx=(0, 8), pady=6)
        return {"win": mag, "canvas": canvas, "cells": cells, "sw": sw, "info": info}

    def poll():
        if not st["on"]:
            return
        if key_down(0x1B):              # Esc cancels
            stop()
            return
        for vk, (dx, dy) in ARROW_STEPS.items():   # arrow keys: move the pointer 1 px per press
            down = key_down(vk)
            if down and not st["keys"].get(vk):
                x0, y0 = cursor_xy()
                ctypes.windll.user32.SetCursorPos(x0 + dx, y0 + dy)
            st["keys"][vk] = down
        x, y = cursor_xy()
        grid = pixel_grid(x, y)
        mag = st["mag"]
        for j in range(MAG_N):
            for i in range(MAG_N):
                mag["canvas"].itemconfig(mag["cells"][j][i], fill=grid[j][i] or "#000000")
        centre = grid[MAG_HALF][MAG_HALF] or "#000000"
        r, g, b = (int(centre[k:k + 2], 16) for k in (1, 3, 5))
        mag["sw"].config(bg=centre)
        mag["info"].config(text="RGB: %d, %d, %d\nHex: %s\nX: %d  Y: %d" % (r, g, b, centre, x, y))
        px, py = x + 24, y + 24
        if px + MAG_SIZE + 8 > win.winfo_screenwidth():
            px = x - 24 - MAG_SIZE
        if py + MAG_SIZE + 70 > win.winfo_screenheight():
            py = y - 24 - MAG_SIZE - 70
        mag["win"].geometry("+%d+%d" % (px, py))
        pressed = key_down(0x01)
        if pressed and not st["prev"]:  # left click takes the colour under the centre cell
            hexvar.set(centre)
            stop()
            return
        st["prev"] = pressed
        win.after(30, poll)

    def screen_start():
        if st["on"] or not NT:
            return
        st["on"] = True
        st["prev"] = key_down(0x01)
        st["mag"] = build_mag()
        screen_btn.config(state="disabled")
        win.after(30, poll)

    btns = tk.Frame(win, bg=bg)
    btns.pack(pady=(0, 12))
    tk.Button(btns, text="palette...", command=palette, bd=0, padx=10, pady=3, bg=bg, fg=UI_TEXT,
              activebackground=ED.color("tab_bg")).pack(side="left", padx=6)
    screen_btn = tk.Button(btns, text="screen pick", command=screen_start, bd=0, padx=10, pady=3, bg=bg,
                           fg=UI_TEXT, activebackground=ED.color("tab_bg"), state="normal" if NT else "disabled")
    screen_btn.pack(side="left", padx=6)

    def ok(_e=None):
        v = normalize_hex(hexvar.get())
        if v:
            result["v"] = v
            win.destroy()
        else:
            entry.config(highlightbackground="#a00000", highlightcolor="#a00000")

    foot = tk.Frame(win, bg=bg)
    foot.pack(pady=(0, 14))
    tk.Button(foot, text="ok", command=ok, bd=0, padx=14, pady=4, bg=bg, fg=UI_TEXT,
              activebackground=ED.color("tab_bg")).pack(side="left", padx=10)
    tk.Button(foot, text="cancel", command=win.destroy, bd=0, padx=14, pady=4, bg=bg, fg=UI_TEXT,
              activebackground=ED.color("tab_bg")).pack(side="left", padx=10)
    entry.bind("<Return>", ok)
    win.bind("<Escape>", lambda e: (stop() if st["on"] else win.destroy()))
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    entry.focus_set()
    entry.select_range(0, "end")
    win.grab_set()
    win.wait_window()
    return result["v"]


def ask_tree_mode(owner):
    """Popup when the folder pane colour changes and some folders have their own colour.
    Returns 'all' (force every folder to the new colour), 'keep' (only folders without their own
    colour change), or None when the popup is closed (the change is then not applied)."""
    result = {"v": None}
    win = tk.Toplevel(owner)
    win.title("Folder pane colour")
    win.configure(bg=ED.color("menu_bg"))
    win.transient(owner)
    win.resizable(False, False)
    win.after(300, lambda: ed_dark_titlebar(win, ED.color("header_bg"), ED.color("header_fg")))
    tk.Label(win, text="Some folders have their own font colour.\nApply the new folder pane colour to:",
             bg=ED.color("menu_bg"), fg=UI_TEXT, justify="left", padx=16, pady=12).pack()
    row = tk.Frame(win, bg=ED.color("menu_bg"))
    row.pack(pady=(0, 14))

    def pick(v):
        result["v"] = v
        win.destroy()

    for text, v in (("all font", "all"), ("keep custom font unchanged", "keep")):
        tk.Button(row, text=text, command=lambda v=v: pick(v), bd=0, padx=14, pady=4,
                  bg=ED.color("menu_bg"), fg=UI_TEXT, activebackground=ED.color("tab_bg")).pack(side="left", padx=8)
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.grab_set()
    win.wait_window()
    return result["v"]


def dlg_style(w, bg, fg, font):
    """Paint the labels, buttons and frames of a dialog from the Colors window settings."""
    for c in w.winfo_children():
        cls = c.winfo_class()
        try:
            if cls in ("Label", "Button"):
                c.configure(bg=bg, fg=fg, font=font)
            elif cls == "Frame":
                c.configure(bg=bg)
        except tk.TclError:
            pass
        dlg_style(c, bg, fg, font)


def scroll_dialog(owner):
    """Scroll bar sizes in pixels: an All row, then one row per area. Changes apply at once."""
    top = owner.winfo_toplevel()
    bg, fg = ED.color("dlg_bg"), ED.color("dlg_fg")
    dlg = tk.Toplevel(top)
    dlg.title("Scroll bar size")
    dlg.configure(bg=bg)
    dlg.transient(top)
    dlg.after(300, lambda: ed_dark_titlebar(dlg, ED.color("header_bg"), ED.color("header_fg")))
    tk.Label(dlg, text="", bg=bg).grid(row=0, column=0)
    tk.Label(dlg, text="width px (vertical)", bg=bg, fg=fg).grid(row=0, column=1, padx=8, pady=4)
    tk.Label(dlg, text="height px (horizontal)", bg=bg, fg=fg).grid(row=0, column=2, padx=8, pady=4)
    rows = [("All", SCROLL_AREAS), ("Explorer", ("explorer",)), ("Editor", ("editor",)), ("MD view", ("md",))]
    cells = {}
    for i, (label, _areas) in enumerate(rows, 1):
        tk.Label(dlg, text=label, bg=bg, fg=fg, anchor="w").grid(row=i, column=0, sticky="w", padx=14, pady=4)
        cells[label] = [tk.StringVar(), tk.StringVar()]
        for col, var in ((1, cells[label][0]), (2, cells[label][1])):
            tk.Entry(dlg, textvariable=var, width=6, bg=ED.color("body_bg"), fg=ED.color("body_fg"),
                     insertbackground=ED.color("body_fg"), bd=0, highlightthickness=1,
                     highlightbackground=ED.color("border"), highlightcolor=ED.color("border")).grid(
                row=i, column=col, padx=8, pady=4)

    def show(label, areas):
        if label == "All":
            return
        v, h = ED.settings["scroll_px"][areas[0]]
        cells[label][0].set(str(v))
        cells[label][1].set(str(h))

    def on_change(label, areas, idx):
        def fn(*_):
            s = cells[label][idx].get().strip()
            if not (s.isdigit() and 4 <= int(s) <= 60):
                return
            for a in areas:
                ED.settings["scroll_px"][a][idx] = int(s)
            if label == "All":
                for lbl, ar in rows[1:]:
                    show(lbl, ar)
            resize_scrollbars()
            ed_save_settings(ED.settings)
        return fn

    def reset():
        for a in SCROLL_AREAS:
            ED.settings["scroll_px"][a] = [14, 14]
        for lbl, ar in rows[1:]:
            show(lbl, ar)
        cells["All"][0].set("")
        cells["All"][1].set("")
        resize_scrollbars()
        ed_save_settings(ED.settings)

    for label, areas in rows:
        show(label, areas)
    for label, areas in rows:
        for idx in (0, 1):
            cells[label][idx].trace_add("write", on_change(label, areas, idx))
    btns = tk.Frame(dlg, bg=bg)
    btns.grid(row=5, column=0, columnspan=3, pady=(12, 12))
    for text, cmd in (("reset", reset), ("close", dlg.destroy)):
        tk.Button(btns, text=text, command=cmd, bd=0, padx=14, pady=4, bg=bg,
                  fg=fg, activebackground=ED.color("tab_bg")).pack(side="left", padx=14)


def unified_dialog(owner, element="All"):
    """Colours and font for the explorer and the editor: one element dropdown, with All.
    Fields: font, size, font colour, highlighted font colour, highlight colour, background colour;
    a field the chosen element does not have is greyed out."""
    top = owner.winfo_toplevel()
    pend_x = {k: globals()[k] for k in EXPLORER_DEFAULTS}
    pend_e = {"colors": dict(ED.settings["colors"]), "fonts": dict(ED.settings["fonts"]),
              "sizes": dict(ED.settings["sizes"])}
    pend_xf = {"family": FONT.actual("family"), "size": FONT_SIZE}
    pend_b = {"px": ED.settings["border_px"], "div": ED.settings["divider_px"]}
    FIELDS = (("fg", 1, "font color"), ("hfg", 2, "highlighted font color"),
              ("hbg", 3, "highlight color"), ("bg", 4, "background color"))

    def cget_(slot):
        return pend_x[slot[1]] if slot[0] == "x" else pend_e["colors"][slot[1]]

    def cset_(slot, v):
        if slot[0] == "x":
            pend_x[slot[1]] = v
        else:
            pend_e["colors"][slot[1]] = v

    def fget_(t):
        return pend_xf["family"] if t[0] == "x" else pend_e["fonts"][t[1]]

    def fset_(t, v):
        if t[0] == "x":
            pend_xf["family"] = v
        else:
            pend_e["fonts"][t[1]] = v

    def sget_(t):
        return pend_xf["size"] if t[0] == "x" else pend_e["sizes"][t[1]]

    def sset_(t, v):
        if t[0] == "x":
            pend_xf["size"] = v
        else:
            pend_e["sizes"][t[1]] = v

    def default_color(slot):
        return EXPLORER_DEFAULTS[slot[1]] if slot[0] == "x" else ED_DEFAULTS["colors"][slot[1]]

    def default_font(t):
        return FONT_CHOICES[0] if t[0] == "x" else ED_DEFAULTS["fonts"][t[1]]

    def default_size(t):
        return BASE_SIZE if t[0] == "x" else ED_DEFAULTS["sizes"][t[1]]

    def rows_for(label):
        return ROWS if label == "All" else [r for r in ROWS if r[0] == label]

    def slots(label, field):
        """Colour slots behind one field for the chosen element (All: every element that has it)."""
        idx = dict((f, i) for f, i, _ in FIELDS)[field]
        return list(dict.fromkeys(r[idx] for r in rows_for(label) if r[idx]))

    def font_targets(label):
        return list(dict.fromkeys(r[5] for r in rows_for(label) if r[5]))

    labels = ["All"] + [r[0] for r in ROWS]
    element = ROW_ALIASES.get(element, element)
    fams = set(tkfont.families(ROOT))
    names = list(dict.fromkeys([f for f in FONT_CHOICES if f in fams] +
                               [n for variants in ED.families.values() for _, n in variants]))
    bg, fg = ED.color("dlg_bg"), ED.color("dlg_fg")
    dlg = tk.Toplevel(top)
    dlg.title("Colours and font")
    dlg.configure(bg=bg)
    dlg.transient(top)
    dlg.after(300, lambda: ed_dark_titlebar(dlg, ED.color("header_bg"), ED.color("header_fg")))
    elem_var = tk.StringVar(value="All" if element not in labels else element)
    font_var = tk.StringVar()
    size_var = tk.StringVar()
    cvars = {f: tk.StringVar() for f, _, _ in FIELDS}
    state = {"label": elem_var.get(), "busy": False}

    def styled_menu(var, options, command=None):
        # Dropdown uses the explorer's menu colours (background, text, highlight).
        m = tk.OptionMenu(dlg, var, *options, command=command)
        m.config(bg=BG, fg=MENU_FG, bd=0, highlightthickness=0, width=26,
                 disabledforeground=MENU_FG, activebackground=BG, activeforeground=MENU_FG)
        m["menu"].config(bg=BG, fg=MENU_FG, bd=0, activebackground=SEL, activeforeground=SELTXT)
        return m

    def entry(var):
        return tk.Entry(dlg, textvariable=var, width=12, bg=ED.color("body_bg"), fg=ED.color("body_fg"),
                        disabledbackground=ED.color("body_bg"), disabledforeground=UI_TEXT,
                        insertbackground=ED.color("body_fg"), bd=0, highlightthickness=1,
                        highlightbackground=ED.color("border"), highlightcolor=ED.color("border"))

    def small_button(text, command):
        return tk.Button(dlg, text=text, command=command, bd=0, padx=6, pady=1,
                         bg=ED.color("tab_bg"), fg=UI_TEXT)

    def enable(widget, on):
        widget.config(state="normal" if on else "disabled")

    tk.Label(dlg, text="element", bg=bg, fg=fg, anchor="w").grid(row=0, column=0, sticky="w", padx=14, pady=5)
    elem_menu = styled_menu(elem_var, labels, lambda _v: load())
    elem_menu.grid(row=0, column=1, columnspan=2, sticky="we", padx=6)
    tk.Label(dlg, text="font", bg=bg, fg=fg, anchor="w").grid(row=1, column=0, sticky="w", padx=14, pady=5)
    font_menu = styled_menu(font_var, names)
    font_menu.grid(row=1, column=1, columnspan=2, sticky="we", padx=6)
    tk.Label(dlg, text="size", bg=bg, fg=fg, anchor="w").grid(row=2, column=0, sticky="w", padx=14, pady=5)
    size_spin = tk.Spinbox(dlg, from_=6, to=48, textvariable=size_var, width=6, bg=ED.color("body_bg"),
                           fg=ED.color("body_fg"), bd=0, disabledbackground=ED.color("body_bg"),
                           disabledforeground=UI_TEXT, readonlybackground=ED.color("body_bg"))
    size_spin.grid(row=2, column=1, sticky="w", padx=6)
    entries, picks = {}, {}
    for i, (field, _idx, text) in enumerate(FIELDS):
        r = 3 + i
        tk.Label(dlg, text=text, bg=bg, fg=fg, anchor="w").grid(row=r, column=0, sticky="w", padx=14, pady=5)
        entries[field] = entry(cvars[field])
        entries[field].grid(row=r, column=1, sticky="we", padx=6)
        picks[field] = small_button("...", lambda f=field: pick(f))
        picks[field].grid(row=r, column=2, padx=6)
    normal = tk.Label(dlg, text="Normal text", padx=10, pady=4, anchor="w")
    normal.grid(row=7, column=0, columnspan=3, sticky="we", padx=14, pady=(12, 0))
    highlight = tk.Label(dlg, text="Highlighted text", padx=10, pady=4, anchor="w")
    highlight.grid(row=8, column=0, columnspan=3, sticky="we", padx=14)

    def first(field):
        s = slots(state["label"], field)
        return cget_(s[0]) if s else None

    def refresh():
        family = font_var.get() or "Consolas"
        size = int(size_var.get()) if size_var.get().isdigit() else BASE_SIZE
        text_fg = first("fg") or UI_TEXT
        back = first("bg") or bg
        normal.config(font=(family, size), bg=back, fg=text_fg)
        highlight.config(font=(family, size), bg=first("hbg") or back, fg=first("hfg") or text_fg)

    def load():
        label = elem_var.get()
        state["label"] = label
        state["busy"] = True
        fonts = font_targets(label)
        ft = fonts[0] if fonts else None
        font_var.set(fget_(ft) if ft else "")
        size_var.set(str(sget_(ft)) if ft else "")
        enable(font_menu, bool(ft))
        enable(size_spin, bool(ft))
        for field, _idx, _text in FIELDS:
            v = first(field)
            cvars[field].set(v or "")
            enable(entries[field], v is not None)
            enable(picks[field], v is not None)
        if label in THICK_ROWS:
            border_var.set(str(pend_b[THICK_ROWS[label]]))
            border_lbl.grid()
            border_entry.grid()
        else:
            border_lbl.grid_remove()
            border_entry.grid_remove()
        state["busy"] = False
        refresh()

    def on_color(field):
        if state["busy"]:
            return
        v = normalize_hex(cvars[field].get())
        if v:
            for s in slots(state["label"], field):
                cset_(s, v)
            refresh()

    def on_font(*_):
        fonts = font_targets(state["label"])
        if not state["busy"] and fonts and font_var.get():
            for t in fonts:
                fset_(t, font_var.get())
            refresh()

    def on_size(*_):
        fonts = font_targets(state["label"])
        if not state["busy"] and fonts and size_var.get().isdigit():
            for t in fonts:
                sset_(t, int(size_var.get()))
            refresh()

    def pick(field):
        cur = first(field)
        if cur is None:
            return
        title = dict((f, t) for f, _, t in FIELDS)[field].capitalize()
        res = choose_color(dlg, title, cur)
        if res:
            cvars[field].set(res)

    def fix_entries(_event=None):
        for field, _idx, _text in FIELDS:
            cur = first(field)
            if cur is not None:
                cvars[field].set(normalize_hex(cvars[field].get()) or cur)

    def reset():
        label = state["label"]
        for row in rows_for(label):
            for slot in row[1:5]:
                if slot:
                    cset_(slot, default_color(slot))
        for t in font_targets(label):
            fset_(t, default_font(t))
            sset_(t, default_size(t))
        load()

    def apply():
        global FONT_NAME, FONT_SIZE, SPLIT_PX
        SPLIT_PX = pend_b["div"]
        ED.settings["divider_px"] = pend_b["div"]
        if pend_x["TREE_FG"] != TREE_FG and any(v.get("fg") for v in ITEM_STYLE.values()):
            mode = ask_tree_mode(dlg)
            if mode is None:
                return
            if mode == "all":
                for key in list(ITEM_STYLE):
                    st = dict(ITEM_STYLE[key])
                    st.pop("fg", None)
                    if st:
                        ITEM_STYLE[key] = st
                    else:
                        ITEM_STYLE.pop(key, None)
                save_item_style()
        apply_explorer_palette(pend_x)
        FONT_NAME = pend_xf["family"]
        FONT_SIZE = int(pend_xf["size"])
        FONT.configure(family=FONT_NAME, size=FONT_SIZE)
        style_all()
        for w in list(WINDOWS):
            w.apply_widths()
        ED.settings["border_px"] = pend_b["px"]
        ED.settings["colors"].update(pend_e["colors"])
        ED.settings["fonts"].update(pend_e["fonts"])
        ED.settings["sizes"].update(pend_e["sizes"])
        ED.apply_theme()
        ed_save_settings(ED.settings)
        save_colors()
        for w in list(WINDOWS):
            w.restyle()

    font_var.trace_add("write", on_font)
    size_var.trace_add("write", on_size)
    for field, _idx, _text in FIELDS:
        cvars[field].trace_add("write", lambda *_a, f=field: on_color(f))
        entries[field].bind("<Return>", fix_entries)
        entries[field].bind("<FocusOut>", fix_entries)
    border_var = tk.StringVar()
    border_lbl = tk.Label(dlg, text="thickness px", bg=bg, fg=fg, anchor="w")
    border_entry = entry(border_var)
    border_lbl.grid(row=9, column=0, sticky="w", padx=14, pady=5)
    border_entry.grid(row=9, column=1, sticky="w", padx=6)

    def on_border(*_):
        t = border_var.get().strip()
        if state["label"] in THICK_ROWS and t.isdigit() and 0 <= int(t) <= 12:
            pend_b[THICK_ROWS[state["label"]]] = int(t)

    border_var.trace_add("write", on_border)
    btns = tk.Frame(dlg, bg=bg)
    btns.grid(row=10, column=0, columnspan=3, pady=(16, 12))
    for text, cmd in (("apply", apply), ("reset", reset), ("scroll bars...", lambda: scroll_dialog(dlg)),
                      ("close", dlg.destroy)):
        tk.Button(btns, text=text, command=cmd, bd=0, padx=14, pady=4, bg=bg,
                  fg=fg, activebackground=ED.color("tab_bg")).pack(side="left", padx=14)
    dlg_style(dlg, bg, fg, ED.font("dlg"))
    load()


class Document:
    """One open file or untitled buffer. Text is kept here while its tab is hidden."""

    def __init__(self, path=None, text=""):
        self.path = path
        self.text = text
        self.cursor = "1.0"
        self.modified = False

    @property
    def title(self):
        return os.path.basename(self.path) if self.path else "Untitled"

    def load(self):
        if self.path and os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8", errors="replace") as fh:
                self.text = fh.read()


class ExplorerColors:
    """Colour source for the explorer's thin scroll bars (reads the live explorer colours)."""

    def color(self, key):
        return {"scroll_bg": SCROLL_BG, "scroll_thumb": SCROLL_BD, "scroll_border": SCROLL_EDGE}[key]


EXP_COLORS = ExplorerColors()


SCROLL_AREAS = ("explorer", "editor", "md")
SCROLLBARS = weakref.WeakSet()   # every thin scroll bar, so a size change reaches all of them


def scroll_px(area):
    """(vertical width, horizontal height) in pixels for one scroll bar area."""
    v, h = ED.settings["scroll_px"][area]
    return int(v), int(h)


def resize_scrollbars():
    for sb in list(SCROLLBARS):
        try:
            sb.apply_size()
            sb.draw()
        except tk.TclError:
            SCROLLBARS.discard(sb)


class ThinScrollbar(tk.Canvas):
    """Thin scroll bar drawn on a canvas: a flat trough with a thumb. Vertical by default;
    horizontal=True gives the same bar along the bottom. Colours come from app.color()."""

    MIN_THUMB = 24

    def __init__(self, master, app, command, horizontal=False, area="editor"):
        super().__init__(master, width=14, height=14, highlightthickness=0, bd=0)
        self.app = app
        self.command = command
        self.horizontal = horizontal
        self.area = area
        self.first, self.last = 0.0, 1.0
        self._anchor = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.apply_size()
        SCROLLBARS.add(self)

    def apply_size(self):
        v, h = scroll_px(self.area)
        if self.horizontal:
            self.configure(height=h)
        else:
            self.configure(width=v)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.draw()

    def _length(self):
        return max(1, self.winfo_width() if self.horizontal else self.winfo_height())

    def _pos(self, event):
        return event.x if self.horizontal else event.y

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        self.configure(bg=self.app.color("scroll_bg"))
        self.create_rectangle(0, 0, w, h, fill=self.app.color("scroll_bg"),
                              outline=self.app.color("scroll_border"), width=1)
        length = self._length()
        a, b = self.first * length, self.last * length
        if b - a < self.MIN_THUMB:
            b = min(length, a + self.MIN_THUMB)
        if self.horizontal:
            self.create_rectangle(a + 2, 3, b - 2, h - 3, fill=self.app.color("scroll_thumb"), width=0)
        else:
            self.create_rectangle(3, a + 2, w - 3, b - 2, fill=self.app.color("scroll_thumb"), width=0)

    def _press(self, event):
        length = self._length()
        p = self._pos(event)
        a, b = self.first * length, self.last * length
        if a <= p <= b:
            self._anchor = p - a
        else:
            span = self.last - self.first
            self.command("moveto", max(0.0, p / length - span / 2))
            self._anchor = (self.last - self.first) * length / 2

    def _drag(self, event):
        if self._anchor is None:
            return
        self.command("moveto", max(0.0, (self._pos(event) - self._anchor) / self._length()))


MD_HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
MD_QUOTE = re.compile(r"^>\s?(.*)$")
MD_BUL = re.compile(r"^(\s*)[-*+]\s+(.*)$")
MD_RULE = re.compile(r"\s*(-{3,}|\*{3,}|_{3,})\s*")
MD_INLINE = re.compile(r"\*\*(?=\S)(.+?)\*\*|`([^`\n]+)`|(?<![\w*])\*(?=\S)(.+?)\*(?![\w*])|\[([^\]]+)\]\(([^)\s]+)\)")


MD_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MD_MARKS = re.compile(r"\*\*|`|(?<!\w)\*|\*(?!\w)")


class EditorWindow:
    """One window: custom menu button, tab strip, line numbers and text area."""

    def __init__(self, app, docs=None, geometry=None, host=None):
        self.app = app
        self.docs = []
        self.active = None
        self._drag = None
        self._tabw = {}
        self._loading = False
        self.host = host
        self.pinned = host is not None
        self.hide_cb = None
        self._saved_after = None
        self._md_job = None
        self._hl_job = None   # pending markdown highlight pass in the editor
        self.md_win = self.md_txt = self.md_sb = None
        self.md_delta = 0     # MD window text size change from the body size (Ctrl+wheel in that window)
        self.md_size_now = BASE_SIZE
        self._md_w = 0        # last MD window width, to redraw tables when the window is resized
        self.md_embeds = []   # table boxes placed in the MD text; destroyed on each redraw
        if host is None:
            self.top = tk.Toplevel(app.root)
            self.top.title("BW Markdown Editor")
            self.top.geometry(geometry or "900x640")
            self.top.protocol("WM_DELETE_WINDOW", lambda: self.app.close_window(self))
            self.top.after(300, self.paint_titlebar)
            self.top.bind("<FocusIn>", lambda e: self.app.set_current(self))
            self.win = tk.Frame(self.top)
            self.win.pack(fill="both", expand=True)
        else:
            self.top = None
            self.win = tk.Frame(host)
        self.side_full = SIDE["editor"]
        self.side_w = 150
        self._build()
        for doc in docs or [Document()]:
            self.add_doc(doc, select=False)
        self.switch_to(self.docs[0])

    def set_title(self, text):
        if self.top is not None:
            self.top.title(text)

    def paint_titlebar(self):
        if self.top is not None:
            ed_dark_titlebar(self.top, self.app.color("header_bg"), self.app.color("header_fg"))

    def destroy_window(self):
        if self.top is not None:
            self.top.destroy()
        else:
            self.win.destroy()

    def flash_saved(self):
        """A small Saved box for two seconds after a file is written."""
        if self._saved_after is not None:
            self.win.after_cancel(self._saved_after)
        self.saved_lbl.pack(side="left", padx=8, before=self.stat_lbl)
        self._saved_after = self.win.after(2000, self.hide_saved)

    def hide_saved(self):
        self._saved_after = None
        self.saved_lbl.pack_forget()

    def update_stats(self):
        """Rows and characters of the document in this tab."""
        if not hasattr(self, "stat_lbl"):
            return
        text = self.text.get("1.0", "end-1c")
        rows = int(self.text.index("end-1c").split(".")[0])
        self.stat_lbl.config(text="rows: %d    characters: %d" % (rows, len(text)))

    def bind_shortcuts(self):
        app = self.app
        binds = {
            "<Control-n>": lambda: self.new_tab(),
            "<Control-N>": lambda: app.new_window(),
            "<Control-Shift-N>": lambda: app.new_window(),
            "<Control-o>": lambda: app.open_file(),
            "<Control-s>": lambda: app.save(),
            "<Control-S>": lambda: app.save_as(),
            "<Control-Shift-S>": lambda: app.save_as(),
            "<Control-w>": lambda: app.close_doc(self, self.active),
            "<Control-Shift-K>": lambda: app.style_dialog(),
            "<Control-Shift-k>": lambda: app.style_dialog(),
            "<Control-Shift-F>": lambda: app.style_dialog(),
            "<Control-Shift-f>": lambda: app.style_dialog(),
            "<F1>": lambda: app.style_dialog(),
            "<Control-equal>": lambda: app.zoom(1),
            "<Control-plus>": lambda: app.zoom(1),
            "<Control-minus>": lambda: app.zoom(-1),
            "<Control-underscore>": lambda: app.zoom(-1),
            "<Control-b>": lambda: (toggle_side(side_kind_at_pointer("editor")), "break")[1],
            "<Control-B>": lambda: (toggle_side(side_kind_at_pointer("editor")), "break")[1],
        }
        for seq, fn in binds.items():
            self.text.bind(seq, lambda e, f=fn: (f(), "break")[1])
        self.text.bind("<Control-0>", ctrl_zero)
        self.text.bind("<FocusIn>", lambda e: self.app.set_current(self))

    # ---- layout -------------------------------------------------------
    def _on_drop(self, event):
        """Open files dropped from Explorer or cmdexplorer; other drops are ignored."""
        for path in self.win.tk.splitlist(event.data):
            if os.path.isfile(path):
                doc = Document(path)
                doc.load()
                self.add_doc(doc)
                self.app._remember(path)
        self.win.lift()
        return "copy"

    def _merged_here(self):
        return self.host is not None and merged_on(self.host)

    def mount_bar(self, host, merged):
        """Build the tab column (hamburger, tabs, +) inside host: the editor pane, or the explorer column."""
        old = self.bar
        self._tabw = {}
        old.destroy()
        bar = tk.Frame(host)
        self.bar = bar
        if merged:
            bar.pack(side="top", fill="both", expand=True)
        else:
            bar.pack(side="left", fill="y", before=self.rule)
            bar.pack_propagate(False)
        bar.bind("<Enter>", self.side_enter)
        bar.bind("<Leave>", self.side_leave)
        self.menu_btn = tk.Label(bar, text="\u2261", padx=12, cursor="hand2")
        self.menu_btn.pack(side="top", fill="x")
        self.menu_pop = MenuPop(self.menu_btn, self.editor_menu_items)
        self.tab_strip = tk.Frame(bar)
        self.tab_strip.pack(side="top", fill="both", expand=True)
        self.new_btn = tk.Label(bar, text="+", padx=12, cursor="hand2")
        self.new_btn.pack(side="top", fill="x")
        self.new_btn.bind("<Button-1>", lambda e: self.new_tab())
        if DND_FILES is not None:
            for w in (bar, self.tab_strip):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
        self.app.paint_window(self)
        self._render_tabs()
        self.side_apply()

    def _build(self):
        self.status = tk.Frame(self.win)
        self.status.pack(side="bottom", fill="x")
        self.hbar = ThinScrollbar(self.win, self.app, None, horizontal=True, area="editor")
        self.hbar.pack(side="bottom", fill="x")
        self.stat_lbl = tk.Label(self.status, text="", anchor="e")
        self.stat_lbl.pack(side="right", padx=8, pady=1)
        self.saved_lbl = tk.Label(self.status, text="Saved", anchor="w", padx=8, bd=1, relief="solid")
        self.bar = tk.Frame(self.win)
        self.bar.pack(side="left", fill="y")
        self.bar.pack_propagate(False)
        self.bar.bind("<Enter>", self.side_enter)
        self.bar.bind("<Leave>", self.side_leave)
        self.menu_btn = tk.Label(self.bar, text="≡", padx=12, cursor="hand2")
        self.menu_btn.pack(side="top", fill="x")
        self.hidden_btns = tk.Frame(self.win)          # MD and HL are commands in the menu now
        self.menu_pop = MenuPop(self.menu_btn, self.editor_menu_items)
        self.md_btn = tk.Label(self.hidden_btns, text="MD", padx=10, cursor="hand2")
        self.md_btn.pack(side="top", fill="x")
        self.md_btn.bind("<Button-1>", lambda e: self.open_md_preview())
        self.hl_btn = tk.Label(self.hidden_btns, text="HL", padx=10, cursor="hand2")
        self.hl_btn.pack(side="top", fill="x")
        self.hl_btn.bind("<Button-1>", lambda e: self.app.toggle_highlight(self))
        self.paint_hl()
        self.tab_strip = tk.Frame(self.bar)
        self.tab_strip.pack(side="top", fill="both", expand=True)
        self.new_btn = tk.Label(self.bar, text="+", padx=12, cursor="hand2")
        self.new_btn.pack(side="top", fill="x")
        self.new_btn.bind("<Button-1>", lambda e: self.new_tab())
        self.rule = tk.Frame(self.win, height=self.app.settings["border_px"])
        self.rule.pack(side="top", fill="x")

        body = tk.Frame(self.win)
        body.pack(side="top", fill="both", expand=True)
        self.scroll = ThinScrollbar(body, self.app, self._scrolled, area="editor")
        self.scroll.pack(side="right", fill="y")
        self.lines = tk.Canvas(body, width=52, highlightthickness=0, bd=0)
        self.lines.pack(side="left", fill="y")
        self.text = tk.Text(body, undo=True, bd=0, padx=8, pady=6,
                            highlightthickness=self.app.settings["border_px"], relief="flat",
                            yscrollcommand=self._yscroll, xscrollcommand=self.hbar.set, insertwidth=2)
        self.text.pack(side="left", fill="both", expand=True)
        self.hbar.command = self.text.xview
        self.text.bind("<Shift-MouseWheel>", lambda e: (self.text.xview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyRelease>", lambda e: self.redraw_lines())
        self.text.bind("<MouseWheel>", lambda e: self.win.after_idle(self.redraw_lines))
        self.text.bind("<Configure>", lambda e: self.redraw_lines())
        self.text.bind("<Control-MouseWheel>", self._ctrl_wheel)
        self.text.bind("<Control-Button-4>", lambda e: self.app.zoom(1))
        self.text.bind("<Control-Button-5>", lambda e: self.app.zoom(-1))
        self.bind_shortcuts()
        self.lines.bind("<Button-1>", lambda e: self.text.focus_set())
        # right-click copy/paste: bound on the toplevel so every widget in this editor is covered
        self.win.winfo_toplevel().bind("<Button-3>", self._clip_rclick, add="+")
        if DND_FILES is not None:
            for w in (self.bar, self.tab_strip, self.text, self.lines):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
        self.apply_wrap()
        self.side_apply()

    # ---- far-left column: hamburger, MD and HL buttons, tab list
    @property
    def side_pinned(self):
        return SIDE["editor"]

    def side_collapsed_w(self):
        return collapsed_strip_w()

    def editor_menu_items(self):
        def accel_word(on):
            return "on" if on else "off"
        last = (("Hide editor", "", self.app_hide) if self.pinned else ("Exit", "", lambda: self.app.close_window(self)))
        recent = [("Recent: " + os.path.basename(p), "", (lambda p=p: self.app.open_path(p)))
                  for p in self.app.settings["recent"][:10]]
        return ([("New tab", "Ctrl+N", lambda: self.new_tab()),
                 ("New window", "Ctrl+Shift+N", self.app.new_window),
                 ("Open...", "Ctrl+O", self.app.open_file)]
                + recent
                + [("Save", "Ctrl+S", self.app.save),
                   ("Save as...", "Ctrl+Shift+S", self.app.save_as),
                   ("Close tab", "Ctrl+W", lambda: self.app.close_doc(self, self.active)),
                   None,
                   ("Markdown view", "", self.open_md_preview),
                   ("Highlight markdown", accel_word(self.app.settings.get("md_highlight", True)),
                    lambda: self.app.toggle_highlight(self)),
                   ("Word wrap", accel_word(self.app.settings["word_wrap"]),
                    lambda: self.app.toggle_wrap("word_wrap")),
                   ("Soft wrap", accel_word(self.app.settings["soft_wrap"]),
                    lambda: self.app.toggle_wrap("soft_wrap")),
                   None,
                   ("Zoom in", "Ctrl+=", lambda: self.app.zoom(1)),
                   ("Zoom out", "Ctrl+-", lambda: self.app.zoom(-1)),
                   ("Reset zoom", "Ctrl+0", lambda: self.app.zoom(0)),
                   None,
                   ("Colours...", "Ctrl+Shift+K", self.app.color_dialog),
                   ("Fonts...", "F1", self.app.font_dialog),
                   None,
                   last])

    def app_hide(self):
        if self.hide_cb:
            self.hide_cb()

    def side_apply(self):
        if not hasattr(self, "md_btn"):
            return
        if not self._merged_here():
            self.bar.configure(width=self.side_w if self.side_full else self.side_collapsed_w())
        for doc in self.docs:
            if doc in self._tabw:
                frame, label, close = self._tabw[doc]
                label.config(text=self._tab_text(doc))
                close.config(text="\u00d7" if self.side_full else "")

    def _tab_text(self, doc):
        base = doc.title + (" \u2022" if doc.modified else "")
        return base if self.side_full else base[:1]

    def side_enter(self, _ev=None):
        if self._merged_here():
            merged_refresh(self.host)
            return
        if not self.side_full:
            set_sides_full(True)

    def side_leave(self, _ev=None):
        self.win.after(150, self.side_check)

    def side_check(self):
        if self._merged_here():
            merged_refresh(self.host)
            return
        if SIDE["editor"] or not self.win.winfo_exists():
            return
        try:
            w = self.win.winfo_containing(self.win.winfo_pointerx(), self.win.winfo_pointery())
        except (tk.TclError, KeyError):
            w = None
        inside = w is not None and under(w, self.bar)
        if self.side_full != inside:
            set_sides_full(inside)

    # ---- MD button: rendered markdown in its own window, following the active document
    def open_md_preview(self):
        if self.active is None:
            return
        win = self.md_win
        if win is None or not win.winfo_exists():
            bg = self.app.color("body_bg")
            win = tk.Toplevel(self.win)
            win.geometry("780x720")
            win.configure(bg=bg)
            frame = tk.Frame(win, bg=bg)
            frame.pack(fill="both", expand=True)
            txt = tk.Text(frame, wrap="word", bd=0, padx=28, pady=16, highlightthickness=0,
                          relief="flat", state="disabled", cursor="arrow", takefocus=0)
            sb = ThinScrollbar(frame, self.app, lambda *a: txt.yview(*a), area="md")
            txt.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            txt.pack(side="left", fill="both", expand=True)
            txt.bind("<Control-MouseWheel>", lambda e: self._md_zoom(1 if e.delta > 0 else -1))
            txt.bind("<Control-Button-4>", lambda e: self._md_zoom(1))
            txt.bind("<Control-Button-5>", lambda e: self._md_zoom(-1))
            txt.bind("<Control-0>", ctrl_zero)
            txt.bind("<Configure>", self._md_resized)
            win.bind("<Escape>", lambda e: win.destroy())
            win.after(300, lambda: ed_dark_titlebar(win, self.app.color("header_bg"), self.app.color("header_fg")))
            self.md_win, self.md_txt, self.md_sb = win, txt, sb
        self._md_refresh()
        win.lift()
        win.focus_set()

    def _md_zoom(self, step):
        """Ctrl+wheel in the MD window: text size up or down; Ctrl+0 returns to the body size."""
        self.md_delta = 0 if step == 0 else max(-12, min(36, self.md_delta + step))
        self._md_refresh()
        return "break"

    def _md_resized(self, e):
        if e.width != self._md_w:
            self._md_w = e.width
            self._md_later()

    def _md_later(self):
        if self._md_job is not None:
            self.win.after_cancel(self._md_job)
        self._md_job = self.win.after(150, self._md_refresh)

    def _md_refresh(self):
        self._md_job = None
        win = self.md_win
        if win is None or not win.winfo_exists() or self.active is None:
            return
        t = self.md_txt
        c = self.app.color
        fam, base = self.app.font("body")
        size = max(6, min(48, base + self.md_delta))
        win.title("MD view - %s" % self.active.title)
        t.configure(font=(fam, size), bg=c("body_bg"), fg=c("body_fg"), selectbackground=c("body_sel_bg"),
                    selectforeground=c("body_sel_fg"), inactiveselectbackground=c("body_sel_bg"))
        self.md_sb.draw()
        for lvl in range(1, 7):
            t.tag_configure("h%d" % lvl, font=(fam, size + (7 - lvl) * 2, "bold"),
                            foreground=c("header_fg"), spacing1=12, spacing3=6)
        t.tag_configure("para", spacing1=4, spacing3=4)
        t.tag_configure("b", font=(fam, size, "bold"))
        t.tag_configure("i", font=(fam, size, "italic"))
        t.tag_configure("code", font=(fam, size), background=c("code_bg"))
        t.tag_configure("pre", font=(fam, size), background=c("code_bg"),
                        lmargin1=18, lmargin2=18, spacing1=4, spacing3=4)
        t.tag_configure("tbl", font=(fam, size), foreground=c("body_fg"))
        t.tag_configure("quote", foreground=c("tab_fg"), lmargin1=22, lmargin2=22, spacing1=4, spacing3=4)
        t.tag_configure("link", foreground=c("header_fg"), underline=True)
        t.tag_raise("sel")       # selected text shows over code blocks and other tag colours
        keep = t.yview()[0]
        t.configure(state="normal")
        for f in self.md_embeds:
            f.destroy()
        self.md_embeds = []
        self.md_size_now = size
        t.delete("1.0", "end")
        lines = self.text.get("1.0", "end-1c").split("\n")
        in_code = False
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("```"):
                in_code = not in_code
                i += 1
                continue
            if in_code:
                t.insert("end", line + "\n", ("pre",))
                i += 1
                continue
            if line.lstrip().startswith("|") and i + 1 < len(lines) and MD_TABLE_SEP.match(lines[i + 1]):
                j = i
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    j += 1
                self._md_table(lines[i:j])
                i = j
                continue
            m = MD_HEAD.match(line)
            if m:
                self._md_inline(m.group(2), ("h%d" % len(m.group(1)),))
            elif MD_QUOTE.match(line):
                self._md_inline(MD_QUOTE.match(line).group(1), ("quote",))
            elif MD_RULE.fullmatch(line):
                t.insert("end", "\u2500" * 40, ("quote",))
            elif MD_BUL.match(line):
                m = MD_BUL.match(line)
                t.insert("end", m.group(1) + "\u2022  ", ("para",))
                self._md_inline(m.group(2), ("para",))
            else:
                self._md_inline(line, ("para",))
            t.insert("end", "\n")
            i += 1
        t.configure(state="disabled")
        t.yview_moveto(keep)

    def _md_table(self, lines):
        """Table spans the full width of the MD window. Columns stretch to fill it; only a table
        wider than the window gets a horizontal scroll bar, which hides again when not needed."""
        t = self.md_txt
        c = self.app.color
        fam = self.app.font("body")[0]
        size = self.md_size_now

        def cells(line):
            s = line.strip()
            if s.startswith("|"):
                s = s[1:]
            if s.endswith("|"):
                s = s[:-1]
            return [MD_MARKS.sub("", MD_LINK.sub(r"\1", x.strip())) for x in s.split("|")]

        rows = [cells(l) for k, l in enumerate(lines) if k != 1]
        n = max(len(r) for r in rows)
        rows = [r + [""] * (n - len(r)) for r in rows]
        w = [max(len(r[j]) for r in rows) for j in range(n)]

        cw = max(1, tkfont.Font(family=fam, size=size).measure("0"))
        avail = max(20, (t.winfo_width() - 90) // cw)
        extra = avail - (sum(w) + 3 * n + 1)
        if extra > 0:
            share, rem = divmod(extra, n)
            w = [x + share + (1 if j < rem else 0) for j, x in enumerate(w)]

        def rule(left, mid, right):
            return left + mid.join("\u2500" * (x + 2) for x in w) + right

        def line(cs):
            return "\u2502" + "\u2502".join(" " + cell.ljust(x) + " " for cell, x in zip(cs, w)) + "\u2502"

        out = [rule("\u250c", "\u252c", "\u2510")]
        for k, r in enumerate(rows):
            out.append(line(r))
            if k == 0:
                out.append(rule("\u251c", "\u253c", "\u2524"))
        out.append(rule("\u2514", "\u2534", "\u2518"))

        frame = tk.Frame(t, bg=c("body_bg"))
        tt = tk.Text(frame, wrap="none", bd=0, highlightthickness=0, padx=6, pady=2,
                     height=len(out), width=min(len(out[0]), avail),
                     font=(fam, size), bg=c("body_bg"), fg=c("body_fg"), cursor="arrow", takefocus=0,
                     selectbackground=c("body_sel_bg"), selectforeground=c("body_sel_fg"),
                     inactiveselectbackground=c("body_sel_bg"))
        hs = ThinScrollbar(frame, self.app, tt.xview, horizontal=True, area="md")

        def xset(a, b):
            hs.set(a, b)
            if float(a) <= 0.0 and float(b) >= 1.0:
                if hs.winfo_manager():
                    hs.pack_forget()
            elif not hs.winfo_manager():
                hs.pack(side="top", fill="x")

        tt.configure(xscrollcommand=xset)
        tt.insert("1.0", "\n".join(out))
        tt.tag_configure("b", font=(fam, size, "bold"))
        tt.tag_raise("sel")
        tt.tag_add("b", "2.0", "2.end")
        tt.configure(state="disabled")
        tt.pack(side="top")
        tt.bind("<Shift-MouseWheel>", lambda e: (tt.xview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        t.window_create("end", window=frame)
        t.insert("end", "\n", ("para",))
        self.md_embeds.append(frame)

    def _md_inline(self, s, base=()):
        pos = 0
        for m in MD_INLINE.finditer(s):
            self._md_put(s[pos:m.start()], base)
            if m.group(1) is not None:
                self._md_put(m.group(1), base + ("b",))
            elif m.group(2) is not None:
                self._md_put(m.group(2), base + ("code",))
            elif m.group(3) is not None:
                self._md_put(m.group(3), base + ("i",))
            else:
                self._md_put(m.group(4), base + ("link",))
            pos = m.end()
        self._md_put(s[pos:], base)

    def _md_put(self, s, tags=()):
        if not s:
            return
        if tags:
            self.md_txt.insert("end", s, tags)
        else:
            self.md_txt.insert("end", s)

    def _clip_rclick(self, event):
        """Right-click in this editor: with a highlight in the editor text, copy it and clear the
        highlight; with no highlight, paste the clipboard at the insertion cursor."""
        w = str(event.widget)
        base = str(self.win)
        if not (w == base or w.startswith(base + ".")):
            return None
        text = self.text
        if text.tag_ranges("sel"):
            picked = text.get("sel.first", "sel.last")
            text.clipboard_clear()
            text.clipboard_append(picked)
            text.tag_remove("sel", "1.0", "end")
        else:
            try:
                data = text.clipboard_get()
            except tk.TclError:          # clipboard empty or not text
                return "break"
            text.edit_separator()
            text.insert("insert", data)
            text.edit_separator()
            text.see("insert")
        text.focus_set()
        return "break"

    def _ctrl_wheel(self, event):
        self.app.zoom(1 if event.delta > 0 else -1)
        return "break"

    def _show_menu(self, event=None):
        self.app.build_menu(self)
        x = self.menu_btn.winfo_rootx()
        y = self.menu_btn.winfo_rooty() + self.menu_btn.winfo_height()
        self.app.menu.tk_popup(x, y)

    # ---- scrolling and line numbers ------------------------------------
    def _yscroll(self, first, last):
        self.scroll.set(first, last)
        self.redraw_lines()

    def _scrolled(self, *args):
        self.text.yview(*args)
        self.redraw_lines()

    def redraw_lines(self):
        self.lines.delete("all")
        if not self.text.winfo_ismapped():
            return
        top = int(float(self.text.index("@0,0")))
        bottom = int(float(self.text.index("@0,%d" % self.text.winfo_height())))
        width = self.lines.winfo_width()
        for n in range(top, bottom + 2):
            info = self.text.dlineinfo("%d.0" % n)
            if info is None:
                continue
            self.lines.create_text(width - 8, info[1] + 6, anchor="ne",
                                   text=str(n), font=self.app.font("linenum"),
                                   fill=self.app.color("linenum_fg"))

    # ---- wrapping --------------------------------------------------------
    def apply_wrap(self):
        s = self.app.settings
        if s["word_wrap"]:
            mode = "word"
        elif s["soft_wrap"]:
            mode = "char"
        else:
            mode = "none"
        self.text.configure(wrap={"word": tk.WORD, "char": tk.CHAR, "none": tk.NONE}[mode])
        self.redraw_lines()

    # ---- documents and tabs --------------------------------------------
    def add_doc(self, doc, select=True):
        self.docs.append(doc)
        self._render_tabs()
        if select:
            self.switch_to(doc)

    def remove_doc(self, doc):
        if self.active is doc:
            self._store_active()
            self.active = None
        self.docs.remove(doc)
        self._render_tabs()

    def new_tab(self):
        doc = Document()
        self.add_doc(doc)
        return doc

    def _store_active(self):
        if self.active is None:
            return
        self.active.text = self.text.get("1.0", "end-1c")
        self.active.cursor = self.text.index("insert")
        self.active.yview = self.text.yview()[0]

    def switch_to(self, doc):
        if doc is self.active:
            return
        self._store_active()
        self.active = doc
        self._loading = True
        self.text.delete("1.0", "end")
        self.text.insert("1.0", doc.text)
        self.text.edit_reset()
        self.text.mark_set("insert", doc.cursor)
        self.text.see("insert")
        self.text.edit_modified(False)
        self._loading = False
        self._render_tabs()
        self.set_title("%s - BW Markdown Editor" % doc.title)
        self._md_refresh()
        self.text.focus_set()
        self.redraw_lines()
        self._highlight()

    def _on_modified(self, event=None):
        if self._loading or self.active is None:
            return
        if self.text.edit_modified():
            self.active.modified = True
            self.text.edit_modified(False)
            self._render_tabs()
            self._md_later()
            self._hl_later()

    # ---- markdown highlight in the editor (MD window is not affected) ----
    HL_TAGS = ("hl_head", "hl_bold", "hl_code", "hl_quote", "hl_link", "hl_mark", "hl_num",
               "hl_com", "hl_str", "hl_kw", "hl_deco")
    # Python: one pass per line; group number picks the colour tag.
    PY_TOK = re.compile(
        r"""(#.*$)"""
        r"""|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
        r"""|(\b(?:False|None|True|and|as|assert|async|await|break|class|continue|def|del|"""
        r"""elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|"""
        r"""or|pass|raise|return|try|while|with|yield)\b)"""
        r"""|(\b\d+(?:\.\d+)?\b)"""
        r"""|(^\s*@\w+)""")
    PY_TAGS = {1: "hl_com", 2: "hl_str", 3: "hl_kw", 4: "hl_num", 5: "hl_deco"}

    def _hl_config(self):
        """Colours follow the default dark theme of VS Code (Dark Modern)."""
        fam, size = self.app.font("body")
        t = self.text
        t.tag_configure("hl_head", foreground="#569cd6", font=(fam, size, "bold"))
        t.tag_configure("hl_bold", font=(fam, size, "bold"))
        t.tag_configure("hl_code", foreground="#ce9178")
        t.tag_configure("hl_quote", foreground="#6a9955")
        t.tag_configure("hl_link", foreground="#3794ff", underline=True)
        t.tag_configure("hl_mark", foreground="#d7ba7d")
        t.tag_configure("hl_num", foreground="#b5cea8")
        t.tag_configure("hl_com", foreground="#6a9955")
        t.tag_configure("hl_str", foreground="#ce9178")
        t.tag_configure("hl_kw", foreground="#569cd6")
        t.tag_configure("hl_deco", foreground="#dcdcaa")
        t.tag_raise("sel")       # selected text keeps Editor: text highlight colours over these

    def paint_hl(self):
        """HL button: blue while highlighting is on, dim when off."""
        on = self.app.settings.get("md_highlight", True)
        self.hl_btn.config(bg=self.app.color("header_bg"), fg=self.app.color("header_fg"),
                           font=self.app.font("header"), text="HL")

    def _hl_later(self):
        """Re-colour a moment after typing stops, so fast typing stays smooth."""
        if self._hl_job is not None:
            self.win.after_cancel(self._hl_job)
        self._hl_job = self.win.after(120, self._highlight)

    def _highlight(self):
        self._hl_job = None
        t = self.text
        for tag in self.HL_TAGS:
            t.tag_remove(tag, "1.0", "end")
        if not self.app.settings.get("md_highlight", True):
            return
        self._hl_config()
        if self.active is not None and (self.active.path or "").lower().endswith(".py"):
            self._highlight_py()
            return
        in_code = False
        for n, line in enumerate(t.get("1.0", "end-1c").split("\n"), 1):
            def at(c, n=n):
                return "%d.%d" % (n, c)
            if line.lstrip().startswith("```"):
                t.tag_add("hl_code", at(0), at(len(line)))
                in_code = not in_code
                continue
            if in_code:
                t.tag_add("hl_code", at(0), at(len(line)))
                continue
            if MD_HEAD.match(line):
                t.tag_add("hl_head", at(0), at(len(line)))
                continue
            if MD_QUOTE.match(line):
                t.tag_add("hl_quote", at(0), at(len(line)))
                continue
            mark = re.match(r"^(\s*)([-*+]|\d+[.)])\s", line)
            if mark:
                t.tag_add("hl_mark", at(mark.start(2)), at(mark.end(2)))
            for mm in MD_INLINE.finditer(line):
                if mm.group(2) is not None:
                    tag = "hl_code"
                elif mm.group(1) is not None or mm.group(3) is not None:
                    tag = "hl_bold"
                elif mm.group(4) is not None:
                    tag = "hl_link"
                else:
                    continue
                t.tag_add(tag, at(mm.start()), at(mm.end()))

    def _highlight_py(self):
        """Python colours: comments, strings, keywords, numbers, decorators.
        Strings that span several lines are coloured only on their first line."""
        t = self.text
        for n, line in enumerate(t.get("1.0", "end-1c").split("\n"), 1):
            for mm in self.PY_TOK.finditer(line):
                g = next(i for i in range(1, 6) if mm.group(i) is not None)
                t.tag_add(self.PY_TAGS[g], "%d.%d" % (n, mm.start(g)), "%d.%d" % (n, mm.end(g)))

    def _render_tabs(self):
        frames = self._tabw
        for doc in list(frames):
            if doc not in self.docs:
                frames.pop(doc)[0].destroy()
        for doc in self.docs:
            if doc not in frames:
                frame = tk.Frame(self.tab_strip, padx=0, pady=0, cursor="hand2")
                label = tk.Label(frame, font=self.app.font("tab"), cursor="hand2", padx=8, pady=0,
                                 anchor="w", justify="left")
                label.pack(side="left")
                close = tk.Label(frame, text="×", padx=6, pady=0, cursor="hand2", font=self.app.font("tab"))
                close.pack(side="left")
                for w in (frame, label):
                    w.bind("<Button-1>", lambda e, d=doc: self._tab_press(e, d))
                    w.bind("<B1-Motion>", self._tab_motion)
                    w.bind("<ButtonRelease-1>", self._tab_release)
                close.bind("<Button-1>", lambda e, d=doc: self.app.close_doc(self, d))
                frames[doc] = (frame, label, close)
            frame, label, close = frames[doc]
            label.config(text=self._tab_text(doc), font=self.app.font("tab"))
            close.config(font=self.app.font("tab"))
            self.app.paint_tab(frame, label, close, doc is self.active)
        # frames are re-packed, never destroyed, so a drag in progress keeps its widget
        for doc in self.docs:
            frames[doc][0].pack_forget()
        for doc in self.docs:
            frames[doc][0].pack(side="top", fill="x", pady=(0, 1))   # 1 px between tabs
        self.app.paint_window(self)
        self.update_stats()

    # ---- press a tab: click selects it, drag reorders it or moves it to another window
    def _tab_press(self, event, doc):
        self._drag = {"doc": doc, "x": event.x_root, "y": event.y_root, "moved": False}

    def _tab_motion(self, event):
        d = self._drag
        if not d:
            return
        if not d["moved"]:
            if abs(event.x_root - d["x"]) <= 6 and abs(event.y_root - d["y"]) <= 6:
                return
            d["moved"] = True
            self.win.config(cursor="fleur")
        if self._in_strip(event.x_root):
            self._reorder(d["doc"], event.y_root)

    def _in_strip(self, x):
        left = self.tab_strip.winfo_rootx()
        return left - 12 <= x <= left + self.tab_strip.winfo_width() + 12

    def _reorder(self, doc, y):
        """Move the dragged tab to the slot under the pointer, inside this window."""
        self.win.update_idletasks()
        idx = 0
        for other in self.docs:
            if other is doc:
                continue
            frame = self._tabw[other][0]
            if y > frame.winfo_rooty() + frame.winfo_height() // 2:
                idx += 1
        if idx != self.docs.index(doc):
            self.docs.remove(doc)
            self.docs.insert(idx, doc)
            self._render_tabs()

    def _tab_release(self, event):
        drag, self._drag = self._drag, None
        self.win.config(cursor="")
        if not drag:
            return
        if not drag["moved"]:
            self.switch_to(drag["doc"])
            return
        target = self.app.window_at(event.x_root, event.y_root)
        if target is self:
            return
        self.app.move_doc(drag["doc"], self, target, event.x_root, event.y_root)


class EdApp:
    """Owns the hidden root, all windows, settings and file operations."""

    def __init__(self, root):
        self.root = root
        self.settings = ed_load_settings()
        self.settings.setdefault("recent", [])
        self.families = ed_installed_families(root)
        valid = {name for variants in self.families.values() for _, name in variants}
        fallback = next(iter(self.families.values()))[0][1]
        for target, name in list(self.settings["fonts"].items()):
            if name not in valid:
                self.settings["fonts"][target] = fallback
        self.windows = []
        self.current = None

    # ---- helpers -------------------------------------------------------
    def color(self, key):
        return self.settings["colors"][key]

    def font(self, target):
        return (self.settings["fonts"][target], self.settings["sizes"][target])

    def set_current(self, window):
        self.current = window

    def _bind_shortcuts(self):
        r = self.root
        binds = {
            "<Control-n>": lambda e: self.cur().new_tab(),
            "<Control-N>": lambda e: self.new_window(),
            "<Control-Shift-N>": lambda e: self.new_window(),
            "<Control-o>": lambda e: self.open_file(),
            "<Control-s>": lambda e: self.save(),
            "<Control-S>": lambda e: self.save_as(),
            "<Control-Shift-S>": lambda e: self.save_as(),
            "<Control-w>": lambda e: self.close_doc(self.cur(), self.cur().active),
            "<Control-Shift-K>": lambda e: self.color_dialog(),
            "<Control-Shift-k>": lambda e: self.color_dialog(),
            "<Control-Shift-F>": lambda e: self.font_dialog(),
            "<Control-Shift-f>": lambda e: self.font_dialog(),
            "<F11>": lambda e: self.toggle_fullscreen(),
            "<Escape>": lambda e: self.set_fullscreen(False),
            "<F1>": lambda e: self.settings_dialog(),
            "<Control-equal>": lambda e: self.zoom(1),
            "<Control-plus>": lambda e: self.zoom(1),
            "<Control-minus>": lambda e: self.zoom(-1),
            "<Control-underscore>": lambda e: self.zoom(-1),
            "<Control-0>": ctrl_zero,
        }
        for seq, fn in binds.items():
            r.bind_all(seq, fn)

    def cur(self):
        if self.current is None or self.current not in self.windows:
            self.current = self.windows[0]
        return self.current

    # ---- windows -------------------------------------------------------
    def new_window(self, docs=None, geometry=None, host=None):
        win = EditorWindow(self, docs=docs, geometry=geometry, host=host)
        self.windows.append(win)
        self.set_current(win)
        self.apply_theme()
        return win

    def window_at(self, x, y):
        for w in self.windows:
            try:
                wx, wy = w.win.winfo_rootx(), w.win.winfo_rooty()
                ww, wh = w.win.winfo_width(), w.win.winfo_height()
            except tk.TclError:
                continue
            if wx <= x < wx + ww and wy <= y < wy + wh:
                return w
        return None

    def move_doc(self, doc, src, target, x, y):
        src.remove_doc(doc)
        if target is None:
            self.new_window(docs=[doc], geometry="900x640+%d+%d" % (x - 60, y - 15))
        else:
            target.add_doc(doc)
            self.set_current(target)
        self._drop_if_empty(src)

    def _drop_if_empty(self, win):
        if win.docs:
            return
        if len(self.windows) > 1 and not win.pinned:
            self.windows.remove(win)
            win.destroy_window()
        else:
            win.new_tab()

    def close_window(self, win):
        if win.pinned:
            return
        dirty = any(d.modified for d in win.docs)
        if dirty and not messagebox.askyesno(
                "Close window", "This window has unsaved changes. Close anyway?"):
            return
        if win in self.windows:
            self.windows.remove(win)
        win.destroy_window()
        if self.windows:
            self.write_session()
        elif not WINDOWS:
            self.root.quit()

    def detach(self, host):
        """Forget the editor pane that lived in a closing explorer window."""
        for w in list(self.windows):
            if w.host is host:
                self.windows.remove(w)

    def restore_into(self, pane):
        """Reload the editor documents saved at last exit. The first pinned set fills the pane;
        the others open as their own editor windows."""
        data = ed_read_session()
        if not data:
            return
        filled = False
        for entry in data.get("windows", []):
            docs = []
            for item in entry.get("docs", []):
                doc = Document(item.get("path"), item.get("text", ""))
                doc.cursor = item.get("cursor", "1.0")
                doc.modified = bool(item.get("modified", False))
                docs.append(doc)
            if not docs:
                continue
            idx = entry.get("active", 0)
            idx = idx if 0 <= idx < len(docs) else 0
            if entry.get("geometry") is None and not filled:
                pane.docs = []
                pane.active = None
                for doc in docs:
                    pane.add_doc(doc, select=False)
                pane.switch_to(docs[idx])
                filled = True
            else:
                win = self.new_window(docs=docs, geometry=entry.get("geometry"))
                win.switch_to(docs[idx])

    def write_session(self):
        """Save every open window: tabs, unsaved text, cursor and modified flags."""
        data = {"windows": []}
        for w in list(self.windows):
            if w.pinned and w.host not in WINDOWS:      # host explorer window already closed
                continue
            try:
                w._store_active()
            except tk.TclError:                          # widgets already destroyed
                continue
            data["windows"].append({
                "geometry": None if w.pinned else w.top.winfo_geometry(),
                "active": w.docs.index(w.active) if w.active in w.docs else 0,
                "docs": [{"path": d.path, "text": d.text, "cursor": d.cursor,
                          "modified": d.modified} for d in w.docs],
            })
        try:
            with open(ED_SESSION_FILE, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
        except OSError:
            pass

    def close_doc(self, win, doc):
        if doc is None:
            return
        if doc.modified:
            answer = messagebox.askyesnocancel(
                "Unsaved changes", "Save changes to %s?" % doc.title)
            if answer is None:
                return
            if answer:
                if not self.save_doc(win, doc):
                    return
        win.remove_doc(doc)
        if not win.docs:
            if len(self.windows) > 1 and not win.pinned:
                self.windows.remove(win)
                win.destroy_window()
            else:
                win.new_tab()

    # ---- files -----------------------------------------------------------
    def open_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Markdown and Python", "*.md *.markdown *.py"),
                       ("Markdown", "*.md *.markdown"), ("Python", "*.py"),
                       ("Text", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        doc = Document(path)
        doc.load()
        self.cur().add_doc(doc)
        self._remember(path)

    def _remember(self, path):
        recent = [p for p in self.settings["recent"] if p != path]
        self.settings["recent"] = ([path] + recent)[:10]
        ed_save_settings(self.settings)

    def save_doc(self, win, doc):
        if doc is win.active:
            win._store_active()
        if not doc.path:
            path = filedialog.asksaveasfilename(defaultextension=".md",
                                                filetypes=[("Markdown", "*.md"), ("All files", "*.*")])
            if not path:
                return False
            doc.path = path
        try:
            with open(doc.path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(doc.text)
        except OSError as exc:
            messagebox.showerror("Save failed", str(exc))
            return False
        doc.modified = False
        self._remember(doc.path)
        win._render_tabs()
        win.flash_saved()
        return True

    def save(self):
        win = self.cur()
        if win.active:
            self.save_doc(win, win.active)

    def save_as(self):
        win = self.cur()
        if win.active:
            win.active.path = None
            self.save_doc(win, win.active)

    def toggle_fullscreen(self):
        win = self.cur().win
        win.attributes("-fullscreen", not bool(win.attributes("-fullscreen")))

    def set_fullscreen(self, on):
        self.cur().win.attributes("-fullscreen", on)

    def toggle_highlight(self, win):
        self.settings["md_highlight"] = not self.settings.get("md_highlight", True)
        ed_save_settings(self.settings)
        win._highlight()
        win.paint_hl()

    def toggle_wrap(self, key):
        self.settings[key] = not self.settings[key]
        if key == "word_wrap" and self.settings[key]:
            self.settings["soft_wrap"] = False
        if key == "soft_wrap" and self.settings[key]:
            self.settings["word_wrap"] = False
        ed_save_settings(self.settings)
        for w in self.windows:
            w.apply_wrap()

    def zoom_xtab(self, step):
        """Ctrl+wheel over the explorer's tab column: the explorer tab size only."""
        sizes = self.settings["sizes"]
        sizes["xtab"] = max(6, min(48, sizes.get("xtab", 10) + step))
        ed_save_settings(self.settings)
        for w in WINDOWS:
            w.paint_tabs()
        refresh_collapsed_strips()

    def zoom_tabs(self, step):
        """Ctrl+wheel over either tab column: one shared tab text size for both columns."""
        sizes = self.settings["sizes"]
        sizes["tab"] = max(6, min(48, sizes["tab"] + step))
        self.apply_theme()
        ed_save_settings(self.settings)

    def zoom(self, step):
        """step > 0 enlarges, step < 0 shrinks, step == 0 resets the body size."""
        sizes = self.settings["sizes"]
        zoomed = ("body", "linenum", "header")   # the top bar (≡ MD HL +) follows the body; tabs keep their own size (Ctrl+wheel over the tab bar)
        if step == 0:
            for key in zoomed:
                sizes[key] = ED_DEFAULTS["sizes"][key]
        else:
            for key in zoomed:
                sizes[key] = max(6, min(48, sizes[key] + step))
        self.apply_theme()
        ed_save_settings(self.settings)

    # ---- menu --------------------------------------------------------------
    def open_path(self, path):
        if not os.path.exists(path):
            messagebox.showerror("Open failed", "File not found:\n%s" % path)
            return
        doc = Document(path)
        doc.load()
        self.cur().add_doc(doc)
        self._remember(path)

    def build_menu(self, win):
        if getattr(self, "menu", None) is not None:
            self.menu.destroy()
        c = self.color
        self.menu = tk.Menu(win.win, tearoff=0, bg=c("menu_bg"), fg=c("menu_fg"),
                            activebackground=c("menu_sel_bg"), activeforeground=c("menu_sel_fg"),
                            font=self.font("menu"), bd=0)
        m = self.menu
        m.add_command(label="New tab", accelerator="Ctrl+N", command=lambda: win.new_tab())
        m.add_command(label="New window", accelerator="Ctrl+Shift+N", command=self.new_window)
        m.add_command(label="Open...", accelerator="Ctrl+O", command=self.open_file)
        recent = tk.Menu(m, tearoff=0, bg=c("menu_bg"), fg=c("menu_fg"), activebackground=c("menu_sel_bg"),
                         activeforeground=c("menu_sel_fg"), font=self.font("menu"))
        if self.settings["recent"]:
            for path in self.settings["recent"]:
                recent.add_command(label=os.path.basename(path), command=lambda p=path: self.open_path(p))
        else:
            recent.add_command(label="(none)", state="disabled")
        m.add_cascade(label="Open recent", menu=recent)
        m.add_separator()
        m.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        m.add_command(label="Save as...", accelerator="Ctrl+Shift+S", command=self.save_as)
        m.add_command(label="Close tab", accelerator="Ctrl+W",
                      command=lambda: self.close_doc(win, win.active))
        m.add_separator()
        word_var = tk.BooleanVar(value=self.settings["word_wrap"])
        soft_var = tk.BooleanVar(value=self.settings["soft_wrap"])
        m.add_checkbutton(label="Word wrap", variable=word_var,
                          command=lambda: self.toggle_wrap("word_wrap"))
        m.add_checkbutton(label="Soft wrap", variable=soft_var,
                          command=lambda: self.toggle_wrap("soft_wrap"))
        hl_var = tk.BooleanVar(value=self.settings.get("md_highlight", True))
        m.add_checkbutton(label="Highlight markdown", variable=hl_var,
                          command=lambda: self.toggle_highlight(win))
        m.add_separator()
        m.add_command(label="Zoom in", accelerator="Ctrl+=", command=lambda: self.zoom(1))
        m.add_command(label="Zoom out", accelerator="Ctrl+-", command=lambda: self.zoom(-1))
        m.add_command(label="Reset zoom", accelerator="Ctrl+0", command=lambda: self.zoom(0))
        m.add_separator()
        m.add_command(label="Colours...", accelerator="Ctrl+Shift+K", command=self.color_dialog)
        m.add_command(label="Fonts...", accelerator="F1", command=self.font_dialog)
        m.add_separator()
        if win.pinned:
            m.add_command(label="Hide editor", command=lambda: win.hide_cb and win.hide_cb())
        else:
            m.add_command(label="Exit", command=lambda: self.close_window(win))

    # ---- theme ---------------------------------------------------------------
    def paint_tab(self, frame, label, close, active):
        bg = self.color("tab_active_bg" if active else "tab_bg")
        fg = self.color("tab_active_fg" if active else "tab_fg")
        for w in (frame, label, close):
            w.config(bg=bg)
        label.config(fg=fg)
        close.config(fg=fg)

    def paint_window(self, win):
        hbg, hfg = self.color("header_bg"), self.color("header_fg")
        win.bar.config(bg=hbg)
        win.tab_strip.config(bg=hbg)
        for btn in (win.menu_btn, win.new_btn):
            btn.config(bg=hbg, fg=hfg, font=self.font("header") if btn is win.new_btn else self.font("tab"))
        for lbl in (win.stat_lbl, win.saved_lbl):
            lbl.config(bg=hbg, fg=hfg, font=self.font("header"))
        win.md_btn.config(bg=hbg, fg=hfg, font=self.font("header"))
        win.paint_hl()
        win.status.config(bg=hbg)

    def apply_theme(self):
        c = self.color
        self.root.configure(bg=c("body_bg"))
        for w in self.windows:
            w.win.configure(bg=c("body_bg"))
            w.rule.config(bg=c("border"), height=self.settings["border_px"])
            w.text.master.config(bg=c("body_bg"))
            w.lines.config(bg=c("linenum_bg"))
            w.text.config(bg=c("body_bg"), fg=c("body_fg"), insertbackground=c("body_fg"),
                          highlightbackground=c("border"), highlightcolor=c("border"),
                          highlightthickness=self.settings["border_px"],
                          selectbackground=c("body_sel_bg"), selectforeground=c("body_sel_fg"),
                          inactiveselectbackground=c("body_sel_bg"), font=self.font("body"))
            w.text.tag_raise("sel")       # selected text shows above the markdown colours
            w.scroll.draw()
            self.paint_window(w)
            w.paint_titlebar()
            w._render_tabs()
            w.apply_wrap()
            w._md_refresh()
        refresh_collapsed_strips()

    # ---- colours and font dialog (Ctrl+Shift+K, Ctrl+Shift+F, F1) ------------
    def color_dialog(self):
        self.style_dialog("body")

    def font_dialog(self):
        self.style_dialog("body")

    def settings_dialog(self):
        self.style_dialog("body")

    def style_dialog(self, element="body"):
        unified_dialog(self.cur().win, element)



def main():
    global ROOT, FONT, ED, TREE_FONT, SPLIT_PX
    if NT:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    start = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else None
    load_colors()
    load_item_style()
    PINS[:] = load_pins()
    load_recent()

    # one hidden Tk root owns every window; the shared font, styles and global bindings live here
    ROOT = RootBase()
    ROOT.withdraw()
    fams = set(tkfont.families())
    default = "Consolas" if (NT or "Consolas" in fams) else "Courier New"
    FONT = tkfont.Font(family=FONT_NAME or default, size=FONT_SIZE)
    ROOT.option_add("*Font", FONT)
    TREE_FONT = tkfont.Font(family=FONT_NAME or default, size=TREE_SIZE)
    style_all()
    ED = EdApp(ROOT)
    SPLIT_PX = int(ED.settings["divider_px"])

    ROOT.bind_all("<MouseWheel>", pane_wheel)
    ROOT.bind_class("Treeview", "<MouseWheel>", pane_wheel)
    ROOT.bind_all("<Control-MouseWheel>",
                  lambda e: ctrl_zoom(e, 1 if e.delta > 0 else -1))
    ROOT.bind_all("<Control-Button-4>", lambda e: ctrl_zoom(e, 1))
    ROOT.bind_all("<Control-Button-5>", lambda e: ctrl_zoom(e, -1))
    bind_tab_cycling(ROOT)
    # Mouse side buttons. Tk numbering differs by platform: Windows reports XButton1/2
    # as buttons 4/5 (wheel arrives as MouseWheel); X11 reports them as 8/9.
    side = ((("<Button-4>", _side_back), ("<Button-5>", _side_forward)) if NT else
            (("<Button-8>", _side_back), ("<Button-9>", _side_forward)))
    for seq, fn in side:
        try:
            ROOT.bind_all(seq, fn)
        except tk.TclError:
            pass

    made = 0
    if not start:
        for s in load_sessions():
            if [p for p in s.get("tabs", []) if isinstance(p, str)]:
                App(seed=s)
                made += 1
    if not made:
        App(start=start)
    if not start and WINDOWS:
        ED.restore_into(WINDOWS[0].pane)
    ROOT.mainloop()
    try:
        ROOT.destroy()
    except tk.TclError:
        pass


if __name__ == "__main__":
    main()