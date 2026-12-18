"""Claude in black and white, with tabs (Windows, PyQt6 WebEngine).

Layout: borderless black address bar on top, vertical tab list on the left,
page on the right. Opens claude.ai first. Anything typed in the address bar
that is not a web address is searched on Google.

Tab list (like Edge vertical tabs):
  - Collapsed (default): narrow strip showing each tab's icon, or its first
    letter. Hover over the strip to expand the full list over the page.
  - Pinned open (Ctrl+B): full list stays; drag its right edge to resize.
  The choice and width are remembered.

Mouse: middle click (wheel press) on a tab closes it.
       Middle click on a link opens it in a new tab in the background;
       the current tab stays shown.
       Right click on a tab turns the black and white effect off for that tab
       (page and tab icon in color); right click again turns it back on.
       Drag a tab out of the tab list and release it outside to open that tab
       in its own window (not possible when it is the only tab).
       Drag a tab onto another window and release it there to move it into that
       window. The tab keeps its page; a window's last tab moves too, and the
       empty window closes.
       Ctrl+wheel over a pane of claude.ai (sidebar, chat, artifacts) zooms only
       that pane (built in since rev11; pane_zoom.py is no longer needed).

Zoom (like cmdexplorer.py: Ctrl+wheel zooms the part under the pointer, the
size is remembered, and a small note in the lower right shows the new size):
  - Ctrl+wheel over the tab list (or its collapsed strip): tab text and icon
    size only, 6 to 48 pt, one point per wheel step, all windows.
  - Ctrl+wheel over the address bar, find bar or suggestion list: their text
    size only, 6 to 48 pt, all windows.
  - Ctrl+wheel over a page that is not claude.ai: page zoom in steps
    (25% to 500%), the same steps as Ctrl+= / Ctrl+-.
  - Ctrl+wheel over a claude.ai page: per-pane zoom, as before.
  - Ctrl+= or Ctrl++ / Ctrl+- or Ctrl+_ : page zoom of the current tab, any site.
  - Ctrl+0 (same as cmdexplorer.py): returns the part under the pointer to
    100% (tab list, address bar, the claude.ai pane under the pointer, else
    the page). If that part is already at 100%, a dialog asks
    "Reset zoom for all sections to 100%?" (default No). Yes returns every
    part to 100%: tab list, address bar, every open tab's page zoom and the
    remembered per-site zoom, and every claude.ai pane zoom, in all windows.
  Page zoom is remembered per site (host) in ui.json and applied to every tab
  of that site; tab list and address bar sizes are remembered in ui.json too.
Keys: Ctrl+T new tab, Ctrl+W close tab, Ctrl+L address bar,
      Ctrl+B pin / collapse tab list,
      Ctrl+Tab / Ctrl+Shift+Tab next / previous tab,
      Ctrl+Shift+B black and white on / off for the current tab (same as right click),
      Ctrl+R or F5 reload, Ctrl+Shift+R reload bypassing the cache,
      Ctrl+F find on page, Ctrl+N new window, Ctrl+Shift+T reopen closed tab,
      Alt+Left / Alt+Right back / forward, Alt+Home home page,
      Ctrl+= / Ctrl+- / Ctrl+0 zoom (see Zoom below), F11 full screen,
      Ctrl+1 to Ctrl+9 select tab (9 = last), Ctrl+PgUp / Ctrl+PgDown tabs,
      Ctrl+Shift+K font, font color and highlight colors.

Open tabs: the windows and tabs open at the last close (addresses and the
active tab) are saved to session.json in the data folder and reopened at launch.

Address bar history: every address entered and every page loaded is saved to
history.json in the data folder. Typing in the address bar suggests matches;
the best match is filled in inline, selected. Tab keeps it (cursor to end),
Enter goes, Backspace removes the suggestion until the text changes again,
Esc closes the suggestion list.

UNOFFICIAL basic browser: no extensions, bookmarks or sync. It keeps its own
login folder (ClaudeBWTabs), separate from claude_bw_browser.py, so both can
run at the same time and each needs its own first sign-in.
"""
import json
import os
import re
import sys
import time
from urllib.parse import quote_plus

from PyQt6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QColor, QCursor, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QPixmap, QShortcut,
)
from PyQt6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

HOME = "https://claude.ai"
WINDOWS = []   # all windows (main and Ctrl+N or dragged-out) are kept here so they are not garbage collected
SESSION_PATH = None   # session.json: open windows and tabs, reopened at launch
SESSION_TIMER = None  # saves the session a moment after each change
SIZE = (1200, 800)
SEARCH = "https://www.google.com/search?q="

# Tab list sizes in pixels.
COLLAPSED_W = 46
DEFAULT_W = 220
MIN_W, MAX_W = 120, 520
DEFAULT_PINNED = False      # False: start collapsed

# Black and white effect (see claude_bw_browser.py for what each value does).
GRAYSCALE = 1.0
CONTRAST = 1.7
BRIGHTNESS = 0.9
USE_MONO_FONT = True
APPLY_TO_ALL_SITES = True   # False: only claude.ai pages get the effect
FONT_STACK = "'Cascadia Code','Cascadia Mono',Consolas,monospace"
# Font choices for Ctrl+Shift+K. None = the default monospace stack above.
FONT_CHOICES = [
    ("Default (monospace)", None),
    ("Consolas", "Consolas,monospace"),
    ("Cascadia Mono", "'Cascadia Mono',monospace"),
    ("Courier New", "'Courier New',monospace"),
    ("Lucida Console", "'Lucida Console',monospace"),
    ("Century Gothic", "'Century Gothic',sans-serif"),
]
FONT_MAP = dict(FONT_CHOICES)
# Gap in pixels between tab rows (0 tighter, 2 looser).
ROW_GAP_PX = 1

# Zoom (Ctrl+wheel / Ctrl+= / Ctrl+- / Ctrl+0), remembered in ui.json.
BASE_PT = 10                # default text size of the tab list and the address bar
MIN_PT, MAX_PT = 6, 48      # same limits as cmdexplorer.py
TAB_PT = BASE_PT            # tab list text size (all windows)
BAR_PT = BASE_PT            # address bar, find bar and suggestion list text size
# Page zoom steps (Edge-like); Ctrl+wheel and Ctrl+= / Ctrl+- move one step.
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.8, 0.9, 1.0,
              1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
PAGE_ZOOM = {}              # site (host) -> zoom factor; 100% is not stored
NOTE_MS = 1200              # how long the zoom note stays shown

CSS = (
    "html{filter:grayscale(%s) contrast(%s) brightness(%s) !important;"
    "background:#000 !important}" % (GRAYSCALE, CONTRAST, BRIGHTNESS)
)
if USE_MONO_FONT:
    CSS += "body,body *{font-family:%s !important}" % FONT_STACK

# Constructed stylesheet: not blocked by the site's content security policy.
INJECT_JS = """
(function () {
  if (window.__bw) return;
  if (!%s && location.hostname.indexOf("claude.ai") < 0) return;
  var css = "%s";
  try {
    var sh = new CSSStyleSheet();
    sh.replaceSync(css);
    document.adoptedStyleSheets = Array.prototype.slice.call(document.adoptedStyleSheets || []).concat([sh]);
    window.__bw = sh;
  } catch (e) {
    var s = document.createElement("style");
    s.textContent = css;
    (document.head || document.documentElement).appendChild(s);
    window.__bw = s;
  }
})();
""" % ("true" if APPLY_TO_ALL_SITES else "false", CSS)

TOGGLE_JS = "if (window.__bw) window.__bw.disabled = !window.__bw.disabled;"
# Set the effect for one tab: off when the tab is in color mode.
BW_SET_JS = "if (window.__bw) window.__bw.disabled = %s;"

APP_QSS = """
QMainWindow, QWidget { background: #000000; color: #9a9a9a;
  font-family: 'Cascadia Code','Cascadia Mono',Consolas,monospace; font-size: 10pt; }
QLineEdit { background: #000000; color: #b0b0b0; border: none; border-radius: 0;
  padding: 9px 12px; selection-background-color: #333333; }
QListWidget { background: #000000; border: none; outline: 0; }
QListWidget::item { padding: 0px 10px; color: #777777; border: none; }
QListWidget::item:selected { background: #121212; color: #c4c4c4; }
QToolTip { background: #111111; color: #b0b0b0; border: none; }
"""

def app_qss(family):
    """App stylesheet; a chosen font overrides the default monospace stack."""
    if not family:
        return APP_QSS
    return APP_QSS + "QMainWindow, QWidget { font-family: %s; }" % family


# Per-pane Ctrl+wheel zoom for claude.ai (was pane_zoom.py rev1; same behavior),
# plus window.__bwPaneZoom.resetAt(x, y) and .resetAll() for Ctrl+0.
# A pane is a large element (most of the window's height, not the full width)
# that sits beside its siblings; small rows, lines and buttons are not zoomed.
# claude.ai's layout can change at any time, so this can stop working after a
# site update.
PANE_ZOOM_JS = r"""
(function () {
  if (window.__bwPaneZoom) return;
  if (location.hostname.indexOf("claude.ai") < 0) return;

  var STEP = 1.1, MIN = 0.5, MAX = 3.0;
  var zooms = new Map();

  function box(el) { return el.getBoundingClientRect(); }

  function isPane(el) {
    var b = box(el);
    return b.height >= window.innerHeight * 0.6 && b.width <= window.innerWidth * 0.95;
  }

  function paneOf(el) {
    var cur = el;
    while (cur && cur !== document.body && cur.parentElement) {
      var p = cur.parentElement;
      var kids = Array.prototype.filter.call(p.children, function (k) {
        var b = box(k);
        return b.width > 0 && b.height > 0;
      });
      if (kids.length >= 2) {
        var lefts = {};
        kids.forEach(function (k) { lefts[Math.round(box(k).left / 8)] = true; });
        if (Object.keys(lefts).length >= 2 && isPane(cur)) return cur;
      }
      cur = p;
    }
    return null;
  }

  function clear(pane) {
    zooms.delete(pane);
    pane.style.removeProperty("zoom");
  }

  window.__bwPaneZoom = {
    // Ctrl+0: the zoomed pane under (x, y) back to 100%. true if one was reset.
    resetAt: function (x, y) {
      var el = document.elementFromPoint(x, y);
      while (el) {
        if (zooms.has(el)) { clear(el); return true; }
        el = el.parentElement;
      }
      return false;
    },
    // Yes in the reset dialog: every pane back to 100%.
    resetAll: function () {
      Array.from(zooms.keys()).forEach(clear);
      return true;
    }
  };

  window.addEventListener("wheel", function (e) {
    if (!e.ctrlKey) return;
    e.preventDefault();
    e.stopPropagation();
    var target = document.elementFromPoint(e.clientX, e.clientY) || e.target;
    var pane = paneOf(target);
    if (!pane) return;
    var cur = zooms.get(pane) || 1;
    var next = e.deltaY < 0 ? cur * STEP : cur / STEP;
    next = Math.min(MAX, Math.max(MIN, next));
    if (Math.abs(next - 1) < 0.01) { clear(pane); return; }
    zooms.set(pane, next);
    pane.style.zoom = String(next);
  }, { capture: true, passive: false });
})();
"""


def install_pane_zoom(profile):
    """Add the per-pane zoom script to a web profile. Call once before pages load."""
    script = QWebEngineScript()
    script.setName("bw-pane-zoom")
    script.setSourceCode(PANE_ZOOM_JS)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    profile.scripts().insert(script)


RESET_TITLE = "Reset zoom"
RESET_TEXT = "Reset zoom for all sections to 100%?"


ROLE_TITLE = Qt.ItemDataRole.UserRole
ROLE_ICON = Qt.ItemDataRole.UserRole + 1


def clamp_pt(v):
    try:
        return max(MIN_PT, min(MAX_PT, int(v)))
    except (TypeError, ValueError):
        return BASE_PT


def zoom_key(url):
    """Site key for remembered page zoom: the host, else the scheme (file, about)."""
    return (url.host() or url.scheme() or "").lower()


def next_zoom(cur, step):
    """Zoom factor step positions away from cur on ZOOM_STEPS (step +1 / -1 / ...)."""
    if step > 0:
        ups = [i for i, z in enumerate(ZOOM_STEPS) if z > cur + 0.005]
        i = (ups[0] if ups else len(ZOOM_STEPS)) + step - 1
    else:
        downs = [i for i, z in enumerate(ZOOM_STEPS) if z < cur - 0.005]
        i = (downs[-1] if downs else -1) + step + 1
    return ZOOM_STEPS[max(0, min(len(ZOOM_STEPS) - 1, i))]


def is_claude(url):
    return "claude.ai" in (url.host() or "")


class CtrlWheel(QObject):
    """App-wide Ctrl+wheel router (like cmdexplorer.py's ctrl_zoom): the event goes
    to the browser window under the pointer, which zooms the part under the pointer."""

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.Wheel
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
                and isinstance(obj, QWidget)):
            win = obj.window()
            if isinstance(win, Browser):
                try:
                    return win.ctrl_wheel(obj, event)
                except RuntimeError:
                    return False
        return False


def resolve(text):
    """Address bar text to URL: web address as typed, otherwise Google search."""
    text = text.strip()
    if "://" in text:
        return QUrl(text)
    if " " not in text and ("." in text or text.startswith("localhost")):
        return QUrl("https://" + text)
    return QUrl(SEARCH + quote_plus(text))


def gray_icon(icon):
    """Favicon converted to grayscale to match the black and white look."""
    if icon is None or icon.isNull():
        return QIcon()
    img = icon.pixmap(32, 32).toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    return QIcon(QPixmap.fromImage(img))


def tab_icon(view):
    """Tab icon: in color when the tab is in color mode, else grayscale."""
    raw = getattr(view, "_raw_icon", None)
    if getattr(view, "_color", False):
        return raw if raw is not None else QIcon()
    return gray_icon(raw)


def valid_hex(text):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (text or "").strip())
    return ("#" + m.group(1).lower()) if m else None


def text_on(hexc):
    """Readable text color on a given background."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return "#101010" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#f2f2f2"


def colors_js(fg, sel, font=None):
    """Page script: sets the font color and the selection (highlight) color.
    Empty values clear the override. font is a CSS font-family list or None.
    Live on the open page, and re-used at page creation."""
    css = ""
    if font:
        css += "body,body *{font-family:%s !important}" % font
    if fg:
        css += "body,body *{color:%s !important}" % fg
    if sel:
        css += "::selection{background:%s !important;color:%s !important}" % (sel, text_on(sel))
    return (
        "(function(){var css=%s;try{"
        "if(!window.__bwc){window.__bwc=new CSSStyleSheet();"
        "document.adoptedStyleSheets=Array.prototype.slice.call(document.adoptedStyleSheets||[]).concat([window.__bwc]);}"
        "window.__bwc.replaceSync(css);"
        "}catch(e){var s=document.getElementById('bw-colors')||document.createElement('style');"
        "s.id='bw-colors';s.textContent=css;(document.head||document.documentElement).appendChild(s);}"
        "})();" % json.dumps(css)
    )


def first_letter(title):
    for ch in title:
        if ch.isalnum():
            return ch.upper()
    return "·"


def _enum_set(enum_cls, names):
    return {getattr(enum_cls, n) for n in names if hasattr(enum_cls, n)}


def write_session():
    """Save the tabs of every visible window (a window closed by the user is not visible)."""
    if SESSION_PATH is None:
        return
    states = [w.snapshot() for w in WINDOWS if w.isVisible()]
    states = [s for s in states if s["tabs"]]
    if not states:
        return
    try:
        with open(SESSION_PATH, "w", encoding="utf-8") as f:
            json.dump(states, f)
    except Exception:
        pass


def load_session(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [s for s in data if isinstance(s, dict) and s.get("tabs")]
    except Exception:
        return []


class History:
    """Visited addresses and typed searches, saved as a JSON list in history.json."""
    MAX = 2000

    def __init__(self, path):
        self.path = path
        self.items = {}     # lower-case text -> [text, count, last time]
        try:
            with open(path, "r", encoding="utf-8") as f:
                for e in json.load(f):
                    self.items[e["text"].lower()] = [e["text"], int(e["count"]), float(e["last"])]
        except Exception:
            pass

    def add(self, text):
        text = re.sub(r"^https?://", "", (text or "").strip())
        if not text or len(text) > 300:
            return
        key = text.lower()
        entry = self.items.get(key)
        if entry:
            entry[0], entry[1], entry[2] = text, entry[1] + 1, time.time()
        else:
            self.items[key] = [text, 1, time.time()]
        if len(self.items) > self.MAX:
            for k in sorted(self.items, key=lambda k: self.items[k][2])[:len(self.items) - self.MAX]:
                del self.items[k]
        self.save()

    def save(self):
        try:
            data = [{"text": t, "count": c, "last": l} for t, c, l in self.items.values()]
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass

    def search(self, query, limit=8):
        """Entries containing the query; prefix matches first, then most visited, then newest."""
        q = re.sub(r"^https?://", "", query.strip().lower())
        if not q:
            return []
        hits = []
        for key, (text, count, last) in self.items.items():
            if q in key:
                hits.append(((0 if key.startswith(q) else 1, -count, -last), text))
        hits.sort()
        return [text for _, text in hits[:limit]]


class Page(QWebEnginePage):
    # Permissions a page may use without a prompt: microphone and camera (voice
    # mode, dictation), clipboard and notifications. Everything else is denied.
    ALLOWED = ("MediaAudioCapture", "MediaVideoCapture", "MediaAudioVideoCapture",
               "ClipboardReadWrite", "Notifications")

    def __init__(self, profile, view, browser):
        super().__init__(profile, view)
        self.browser = browser
        self.setBackgroundColor(QColor("black"))
        self.setup_settings()
        self.setup_permissions()
        self.fullScreenRequested.connect(self.on_fullscreen)

    def setup_settings(self):
        s = self.settings()
        wa = QWebEngineSettings.WebAttribute
        for name, value in (
            ("JavascriptCanAccessClipboard", True),
            ("JavascriptCanPaste", True),
            ("FullScreenSupportEnabled", True),
            ("PlaybackRequiresUserGesture", False),   # voice replies can play audio
            ("ScreenCaptureEnabled", True),
        ):
            if hasattr(wa, name):
                s.setAttribute(getattr(wa, name), value)

    def setup_permissions(self):
        if hasattr(self, "permissionRequested"):          # Qt 6.8 and newer
            from PyQt6.QtWebEngineCore import QWebEnginePermission
            allowed = _enum_set(QWebEnginePermission.PermissionType, self.ALLOWED)

            def on_permission(perm):
                if perm.permissionType() in allowed:
                    perm.grant()
                else:
                    perm.deny()

            self.permissionRequested.connect(on_permission)
        else:                                             # older Qt 6
            allowed = _enum_set(QWebEnginePage.Feature, self.ALLOWED)
            policy = QWebEnginePage.PermissionPolicy

            def on_feature(origin, feature):
                self.setFeaturePermission(
                    origin, feature,
                    policy.PermissionGrantedByUser if feature in allowed
                    else policy.PermissionDeniedByUser)

            self.featurePermissionRequested.connect(on_feature)

    def on_fullscreen(self, request):
        request.accept()
        self.browser.set_page_fullscreen(request.toggleOn())

    def createWindow(self, _type):
        # Links that ask for a new window open as a new tab. A middle click
        # (or Ctrl+click) opens it in the background: the current tab stays shown.
        background = _type == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
        return self.browser.add_tab(None, background=background).page()


class Grip(QWidget):
    """Thin drag handle on the right edge of the pinned tab list."""

    def __init__(self, browser):
        super().__init__(browser.centralWidget())
        self.browser = browser
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            x = self.mapToParent(e.position().toPoint()).x()
            self.browser.set_width(x)

    def mouseReleaseEvent(self, e):
        self.browser.save_settings()


class Browser(QMainWindow):
    def __init__(self, profile, settings_path, history, start=True):
        super().__init__()
        self.profile = profile
        self.settings_path = settings_path
        self.history = history
        self._suppressed = None     # typed text after a Backspace removed the suggestion
        self.matches = []           # history suggestions for the current address text
        self.pinned = DEFAULT_PINNED
        self.expanded_w = DEFAULT_W
        self.hover = False
        self.narrow = None
        self.fs = False
        self.text_color = None      # font color override (None: site default)
        self.hl_color = None        # selection / highlight color override
        self.font_label = None      # font choice name (None: default monospace)
        self._press_item = None     # tab item under a left press (drag out)
        self._closed = []
        self.closed_urls = []
        self.load_settings()

        self.setWindowTitle("Claude (B&W)")
        self.resize(*SIZE)

        self.address = QLineEdit()
        self.address.setPlaceholderText("Search Google or type a web address")
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find on page (Enter: next, Esc: close)")
        self.find.hide()
        self.stack = QStackedWidget()
        self.rail = QWidget()   # reserves the tab list's width in the layout

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.rail)
        body.addWidget(self.stack, 1)

        root = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.address)
        root.addWidget(self.find)
        root.addLayout(body, 1)

        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

        # The tab list floats over the central widget so it can expand over the page.
        self.tabs = QListWidget(central)
        self.tabs.setIconSize(QSize(16, 16))
        self.tabs.setMouseTracking(True)
        self.tabs.installEventFilter(self)
        self.tabs.viewport().installEventFilter(self)
        self.grip = Grip(self)
        # Suggestion list under the address bar; it never takes keyboard focus.
        self.suggest = QListWidget(central)
        self.suggest.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.suggest.hide()
        # Zoom note (lower right of the page), like cmdexplorer.py's status message.
        self.note = QLabel(central)
        self.note.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.note.setStyleSheet("QLabel { background: #111111; color: #b0b0b0; "
                                "border: 1px solid #333333; padding: 4px 10px; font-size: 10pt; }")
        self.note.hide()
        self.note_timer = QTimer(self)
        self.note_timer.setSingleShot(True)
        self.note_timer.timeout.connect(self.note.hide)
        self._wheel_acc = {}        # Ctrl+wheel remainder per zoom target (touchpads send small steps)
        self.apply_ui_sizes()

        self.address.returnPressed.connect(self.navigate)
        self.tabs.currentRowChanged.connect(self.on_row_changed)
        self.address.textEdited.connect(self.on_text_edited)
        self.address.installEventFilter(self)
        self.suggest.itemClicked.connect(self.on_suggest_clicked)

        for keys, fn in (
            ("Ctrl+T", self.new_blank_tab),
            ("Ctrl+W", self.close_tab),
            ("Ctrl+L", self.focus_address),
            ("Ctrl+B", self.toggle_pin),
            ("Ctrl+Tab", lambda: self.step_tab(1)),
            ("Ctrl+Shift+Tab", lambda: self.step_tab(-1)),
            ("Ctrl+Shift+B", self.toggle_effect),
            ("Ctrl+R", self.reload_page),
            ("F5", self.reload_page),
            ("Ctrl+Shift+R", self.hard_reload_page),
            ("Ctrl+Shift+K", self.open_colors),
            ("Ctrl+F", self.show_find),
            ("Ctrl+N", self.new_window),
            ("Ctrl+Shift+T", self.reopen_tab),
            ("Alt+Left", self.go_back),
            ("Alt+Right", self.go_forward),
            ("Alt+Home", self.go_home),
            ("Ctrl+=", lambda: self.zoom_page(1)),
            ("Ctrl++", lambda: self.zoom_page(1)),
            ("Ctrl+-", lambda: self.zoom_page(-1)),
            ("Ctrl+_", lambda: self.zoom_page(-1)),
            ("Ctrl+0", self.reset_zoom_under_pointer),
            ("F11", self.toggle_window_fullscreen),
            ("Ctrl+PgDown", lambda: self.step_tab(1)),
            ("Ctrl+PgUp", lambda: self.step_tab(-1)),
            *[(f"Ctrl+{n}", lambda n=n: self.select_tab(n)) for n in range(1, 10)],
        ):
            QShortcut(QKeySequence(keys), self, activated=fn)

        self.find.returnPressed.connect(self.find_next)
        QShortcut(QKeySequence("Escape"), self.find, activated=self.close_find)

        self.install_colors_script()
        if start:
            self.add_tab(HOME)
        QTimer.singleShot(0, self.relayout)

    # ---- settings ----
    def load_settings(self):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.pinned = bool(data.get("pinned", self.pinned))
            self.expanded_w = max(MIN_W, min(MAX_W, int(data.get("width", self.expanded_w))))
            self.text_color = valid_hex(data.get("text"))
            self.hl_color = valid_hex(data.get("hl"))
            if data.get("font") in FONT_MAP:
                self.font_label = data.get("font") if FONT_MAP[data.get("font")] else None
            load_zoom_settings(data)
        except Exception:
            pass

    def save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump({"pinned": self.pinned, "width": self.expanded_w,
                           "text": self.text_color, "hl": self.hl_color,
                           "font": self.font_label,
                           "tab_pt": TAB_PT, "bar_pt": BAR_PT,
                           "page_zoom": PAGE_ZOOM}, f)
        except Exception:
            pass

    # ---- tab list layout ----
    def set_page_fullscreen(self, on):
        """Page fullscreen (video, presentations): hide bars, fill the screen."""
        self.fs = bool(on)
        for w in (self.address, self.rail, self.tabs, self.grip):
            w.setVisible(not self.fs)
        if self.fs:
            self.showFullScreen()
        else:
            self.showNormal()
            self.relayout()

    def on_download(self, request):
        """Ask where to save a download, then start it."""
        name = request.downloadFileName() or "download"
        start = os.path.join(os.path.expanduser("~"), "Downloads", name)
        path, _ = QFileDialog.getSaveFileName(self, "Save file", start)
        if not path:
            request.cancel()
            return
        request.setDownloadDirectory(os.path.dirname(path))
        request.setDownloadFileName(os.path.basename(path))
        request.accept()

    def relayout(self):
        if self.fs:
            return
        central = self.centralWidget()
        central.layout().activate()
        y = self.address.height() + (self.find.height() if self.find.isVisible() else 0)
        h = max(0, central.height() - y)
        if self.pinned:
            w, rail_w = self.expanded_w, self.expanded_w
        else:
            rail_w = self.collapsed_w()
            w = self.expanded_w if self.hover else rail_w
        self.rail.setFixedWidth(rail_w)
        self.tabs.setGeometry(0, y, w, h)
        self.tabs.raise_()
        self.grip.setVisible(self.pinned)
        self.grip.setGeometry(w - 3, y, 6, h)
        self.grip.raise_()
        narrow = not self.pinned and not self.hover
        if narrow != self.narrow:
            self.narrow = narrow
            self.refresh_items()

    def snapshot(self):
        """Restorable state of this window: tab addresses and the active tab's position."""
        tabs, active = [], 0
        for i in range(self.stack.count()):
            url = self.stack.widget(i).url().toString()
            if not url or url == "about:blank":
                continue
            if i == self.tabs.currentRow():
                active = len(tabs)
            tabs.append(url)
        return {"tabs": tabs, "active": active}

    def note_change(self):
        if SESSION_TIMER is not None:
            SESSION_TIMER.start(800)

    def closeEvent(self, event):
        others = [w for w in WINDOWS if w is not self and w.isVisible()]
        if others:
            self.note_change()      # this window drops out of the saved session
        else:
            write_session()         # last window: save while it is still visible
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()

    def set_width(self, w):
        self.expanded_w = max(MIN_W, min(MAX_W, int(w)))
        self.relayout()

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.hover = False
        self.relayout()
        self.save_settings()

    def eventFilter(self, obj, event):
        if obj is self.address:
            if event.type() == QEvent.Type.KeyPress and self.address_key(event):
                return True
            if event.type() == QEvent.Type.FocusOut:
                self.hide_suggest()
            return super().eventFilter(obj, event)
        if obj is self.tabs or obj is self.tabs.viewport():
            t = event.type()
            if t == QEvent.Type.Enter and not self.pinned:
                self.hover = True
                self.relayout()
            elif t == QEvent.Type.Leave and not self.pinned:
                QTimer.singleShot(200, self.unhover)
            elif (obj is self.tabs.viewport()
                  and t == QEvent.Type.MouseButtonPress
                  and event.button() == Qt.MouseButton.LeftButton):
                self._press_item = self.tabs.itemAt(event.position().toPoint())
            elif (obj is self.tabs.viewport()
                  and t == QEvent.Type.MouseButtonRelease
                  and event.button() == Qt.MouseButton.LeftButton):
                # Released outside the tab list after a press on a tab: pop it out.
                item, self._press_item = self._press_item, None
                if item is not None and not self.cursor_outside_list():
                    # Released inside the tab list: reorder (drop on another tab).
                    drop = self.tabs.itemAt(event.position().toPoint())
                    if drop is None:
                        drop_row = self.tabs.count() - 1
                    else:
                        drop_row = self.tabs.row(drop)
                    self.move_row(self.tabs.row(item), drop_row)
                elif item is not None:
                    target = self.window_under_cursor()
                    if target is not None:
                        self.move_tab_to(item, target)
                    elif self.cursor_outside_list():
                        self.detach_tab(item)
            elif (obj is self.tabs.viewport()
                  and t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
                  and event.button() == Qt.MouseButton.RightButton):
                return True     # right press does not switch tabs
            elif (obj is self.tabs.viewport()
                  and t == QEvent.Type.MouseButtonRelease
                  and event.button() == Qt.MouseButton.RightButton):
                # Right click: color mode on / off for the tab under the cursor.
                item = self.tabs.itemAt(event.position().toPoint())
                if item is not None:
                    self.toggle_tab_color(self.tabs.row(item))
                return True
            elif (obj is self.tabs.viewport()
                  and t == QEvent.Type.MouseButtonRelease
                  and event.button() == Qt.MouseButton.MiddleButton):
                # Middle click (scroll wheel press) closes the tab under the cursor.
                item = self.tabs.itemAt(event.position().toPoint())
                if item is not None:
                    self.close_tab(self.tabs.row(item))
                return True
        return super().eventFilter(obj, event)

    def unhover(self):
        if self.hover and not self.tabs.underMouse():
            self.hover = False
            self.relayout()

    def cursor_outside_list(self):
        return not self.tabs.rect().contains(self.tabs.mapFromGlobal(QCursor.pos()))

    def window_under_cursor(self):
        """Another visible browser window under the cursor, or None."""
        pos = QCursor.pos()
        for w in WINDOWS:
            if w is not self and w.isVisible() and not w.fs and w.frameGeometry().contains(pos):
                return w
        return None

    # ---- tab items ----
    def style_item(self, item):
        title = item.data(ROLE_TITLE) or "New tab"
        icon = item.data(ROLE_ICON)
        has_icon = icon is not None and not icon.isNull()
        item.setToolTip(title)
        item.setIcon(icon if has_icon else QIcon())
        item.setSizeHint(QSize(0, self.tab_row_h()))
        if self.narrow:
            item.setText("" if has_icon else first_letter(title))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            item.setText(title)
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def refresh_items(self):
        for i in range(self.tabs.count()):
            self.style_item(self.tabs.item(i))

    # ---- tabs ----
    def add_tab(self, url, background=False):
        view = QWebEngineView()
        page = Page(self.profile, view, self)
        view.setPage(page)
        item = QListWidgetItem()
        item.setData(ROLE_TITLE, "New tab")
        self.tabs.addItem(item)
        self.style_item(item)
        self.stack.addWidget(view)
        self.wire(view, item)
        if url:
            view.load(QUrl(url))
        if not background or self.tabs.currentRow() < 0:
            self.tabs.setCurrentRow(self.tabs.count() - 1)
        self.note_change()
        return view

    def wire(self, view, item):
        """Connect a page's title, icon and URL to this window's tab item."""
        page = view.page()

        # Callbacks can fire while a closed tab is being destroyed; the item or
        # view may already be gone then. Swallow that instead of crashing.
        def set_title(title):
            try:
                item.setData(ROLE_TITLE, title or "New tab")
                self.style_item(item)
                if self.stack.currentWidget() is view:
                    self.setWindowTitle(title or "Claude (B&W)")
            except RuntimeError:
                pass

        def set_icon(icon):
            try:
                view._raw_icon = icon
                item.setData(ROLE_ICON, tab_icon(view))
                self.style_item(item)
            except RuntimeError:
                pass

        def set_url(u):
            self.note_change()
            try:
                if self.stack.currentWidget() is view and not self.address.hasFocus():
                    self.address.setText(u.toString())
            except RuntimeError:
                pass

        page.titleChanged.connect(set_title)
        page.iconChanged.connect(set_icon)
        page.urlChanged.connect(set_url)
        # Remembered page zoom for the site (applied again after each load,
        # because a new page can start at 100%).
        page.urlChanged.connect(lambda _u: self.apply_page_zoom(view))

        def on_loaded(_ok):
            try:
                self.apply_page_zoom(view)
                if getattr(view, "_color", False):
                    # A new page load brings the effect back; keep color mode.
                    view.page().runJavaScript(BW_SET_JS % "true")
                self.record_visit(view)
            except RuntimeError:
                pass

        view.loadFinished.connect(on_loaded)

    def move_row(self, src, dst):
        """Reorder: move the tab at row src to row dst. The page is not reloaded."""
        n = self.tabs.count()
        if src == dst or not (0 <= src < n) or not (0 <= dst < n):
            return
        view = self.stack.widget(src)
        self.tabs.blockSignals(True)
        item = self.tabs.takeItem(src)
        self.tabs.insertItem(dst, item)
        self.stack.removeWidget(view)
        self.stack.insertWidget(dst, view)
        self.tabs.setCurrentRow(dst)
        self.tabs.blockSignals(False)
        self.on_row_changed(dst)
        self.note_change()

    def take_tab(self, item):
        """Remove a tab from this window without closing its page.
        Returns (view, title, icon), or (None, None, None) if the tab is not here."""
        row = self.tabs.row(item)
        if row < 0:
            return None, None, None
        view = self.stack.widget(row)
        page = view.page()
        # Stop this window's callbacks from reaching the moved page.
        for sig in (page.titleChanged, page.iconChanged, page.urlChanged, view.loadFinished):
            try:
                sig.disconnect()
            except (TypeError, RuntimeError):
                pass
        title, icon = item.data(ROLE_TITLE), item.data(ROLE_ICON)
        self.stack.removeWidget(view)
        taken = self.tabs.takeItem(row)
        self._closed.append(taken)   # keep the item alive until the next close
        del self._closed[:-1]
        return view, title, icon

    def detach_tab(self, item):
        """Move a tab into a new window. The web view is re-parented, not reloaded."""
        if self.tabs.count() < 2:
            return
        view, title, icon = self.take_tab(item)
        if view is None:
            return
        win = Browser(self.profile, self.settings_path, self.history, start=False)
        WINDOWS.append(win)
        win.adopt_tab(view, view.page(), title, icon)
        win.move(QCursor.pos() - QPoint(80, 16))
        win.show()
        blacken_title_bar(win)
        self.note_change()

    def move_tab_to(self, item, target):
        """Move a tab into another window's tab list. The page is not reloaded.
        When it was this window's last tab, this window closes."""
        view, title, icon = self.take_tab(item)
        if view is None:
            return
        target.adopt_tab(view, view.page(), title, icon)
        target.raise_()
        target.activateWindow()
        if self.tabs.count() == 0:
            self.close()
        self.note_change()

    def adopt_tab(self, view, page, title, icon):
        """Take over a tab moved from another window."""
        page.browser = self     # so links and fullscreen requests reach this window
        item = QListWidgetItem()
        item.setData(ROLE_TITLE, title or "New tab")
        item.setData(ROLE_ICON, icon)
        self.tabs.addItem(item)
        self.style_item(item)
        self.stack.addWidget(view)
        self.wire(view, item)
        self.tabs.setCurrentRow(self.tabs.count() - 1)
        view.show()

    def new_blank_tab(self):
        self.add_tab(None)
        self.address.clear()
        self.focus_address()

    def close_tab(self, row=None):
        if row is None or isinstance(row, bool):
            row = self.tabs.currentRow()
        if row < 0 or row >= self.tabs.count():
            return
        view = self.stack.widget(row)
        page = view.page()
        # Stop the dying page from calling back into the window.
        for sig in (page.titleChanged, page.iconChanged, page.urlChanged,
                    page.fullScreenRequested):
            try:
                sig.disconnect()
            except (TypeError, RuntimeError):
                pass
        for name in ("permissionRequested", "featurePermissionRequested"):
            sig = getattr(page, name, None)
            if sig is not None:
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    pass
        url = view.url().toString()
        if url and url != "about:blank":
            self.closed_urls.append(url)
            del self.closed_urls[:-20]
        self.stack.removeWidget(view)
        view.hide()
        item = self.tabs.takeItem(row)
        view.deleteLater()
        self._closed.append(item)   # keep the item alive until the next close
        del self._closed[:-1]
        self.note_change()
        if self.tabs.count() == 0:
            self.add_tab(HOME)

    def step_tab(self, delta):
        n = self.tabs.count()
        if n:
            self.tabs.setCurrentRow((self.tabs.currentRow() + delta) % n)

    def on_row_changed(self, row):
        if row < 0 or row >= self.stack.count():
            return
        self.stack.setCurrentIndex(row)
        view = self.stack.widget(row)
        self.address.setText(view.url().toString())
        self.setWindowTitle(view.title() or "Claude (B&W)")
        self.note_change()

    # ---- address bar ----
    def navigate(self):
        view = self.stack.currentWidget()
        text = self.address.text().strip()
        if view is not None and text:
            self.history.add(text)
            self.hide_suggest()
            self._suppressed = None
            view.load(resolve(text))
            view.setFocus()

    def on_suggest_clicked(self, item):
        self.address.setText(item.text())
        self.navigate()

    def address_key(self, event):
        """Key handling for the address bar. Returns True when the key is used up."""
        key = event.key()
        if key == Qt.Key.Key_Tab.value and self.address.hasSelectedText():
            # Keep the inline suggestion and move the cursor to its end.
            self.address.deselect()
            self.address.setCursorPosition(len(self.address.text()))
            self.hide_suggest()
            return True
        if key == Qt.Key.Key_Backspace.value and self.address.hasSelectedText():
            # Backspace removes the inline suggestion; no new one until the text changes.
            self._suppressed = self.address.text()[:self.address.selectionStart()]
            return False
        if key == Qt.Key.Key_Escape.value and self.suggest.isVisible():
            self.hide_suggest()
            return True
        return False

    def on_text_edited(self, text):
        if self._suppressed is not None and text == self._suppressed:
            self.show_matches(text, inline=False)
            return
        self._suppressed = None
        self.show_matches(text, inline=True)

    def show_matches(self, text, inline):
        q = text.strip()
        self.matches = self.history.search(q) if q else []
        if not self.matches:
            self.hide_suggest()
            return
        self.suggest.clear()
        self.suggest.addItems(self.matches)
        self.suggest.setCurrentRow(0)
        row_h = QFontMetrics(self.pt_font(BAR_PT)).height() + 8
        h = min(len(self.matches), 8) * row_h + 4
        self.suggest.setGeometry(self.address.x(), self.address.y() + self.address.height(),
                                 self.address.width(), h)
        self.suggest.show()
        self.suggest.raise_()
        top = self.matches[0]
        if inline and not text.lower().startswith(("http://", "https://")) \
                and top.lower().startswith(text.lower()) and len(top) > len(text):
            self.address.setText(top)
            self.address.setSelection(len(text), len(top) - len(text))

    def hide_suggest(self):
        self.suggest.hide()
        self.matches = []

    def record_visit(self, view):
        url = view.url().toString()
        if url.startswith(("http://", "https://")) and not url.startswith(SEARCH):
            self.history.add(url)

    def focus_address(self):
        self.address.setFocus()
        self.address.selectAll()

    def go_back(self):
        view = self.stack.currentWidget()
        if view is not None:
            view.back()

    def go_forward(self):
        view = self.stack.currentWidget()
        if view is not None:
            view.forward()

    def go_home(self):
        view = self.stack.currentWidget()
        if view is not None:
            view.load(QUrl(HOME))

    # ---- zoom (like cmdexplorer.py) ----
    def pt_font(self, pt):
        f = QFont(self.font())
        f.setPointSize(pt)
        return f

    def tab_icon_px(self):
        return max(12, round(16 * TAB_PT / BASE_PT))

    def tab_row_h(self):
        return max(QFontMetrics(self.pt_font(TAB_PT)).height(), self.tab_icon_px()) + ROW_GAP_PX

    def collapsed_w(self):
        return max(COLLAPSED_W, self.tab_icon_px() + 30)

    def apply_ui_sizes(self):
        """Tab list and address bar text sizes (TAB_PT, BAR_PT) for this window."""
        self.tabs.setStyleSheet("QListWidget { font-size: %dpt; }" % TAB_PT)
        px = self.tab_icon_px()
        self.tabs.setIconSize(QSize(px, px))
        self.address.setStyleSheet("QLineEdit { font-size: %dpt; }" % BAR_PT)
        self.find.setStyleSheet("QLineEdit { font-size: %dpt; }" % BAR_PT)
        self.suggest.setStyleSheet("QListWidget { font-size: %dpt; }" % BAR_PT)
        self.hide_suggest()
        self.refresh_items()
        self.narrow = None          # re-style the items on the next layout
        self.relayout()

    def show_note(self, text):
        """Small note in the lower right of the page area (like cmdexplorer.py's msg)."""
        if self.fs:
            return
        self.note.setText(text)
        self.note.adjustSize()
        g = self.stack.geometry()
        self.note.move(max(0, g.right() - self.note.width() - 12),
                       max(0, g.bottom() - self.note.height() - 12))
        self.note.show()
        self.note.raise_()
        self.note_timer.start(NOTE_MS)

    def zoom_target(self, w):
        """Which part a widget belongs to: 'tabs', 'bar', a page view, or None."""
        while w is not None:
            if w is self.tabs or w is self.grip:
                return "tabs"
            if w is self.address or w is self.find or w is self.suggest:
                return "bar"
            if isinstance(w, QWebEngineView):
                return w if self.stack.indexOf(w) >= 0 else None
            if w is self:
                return None
            w = w.parentWidget()
        return None

    def ctrl_wheel(self, w, event):
        """Ctrl+wheel over this window. Returns True when the wheel is used here."""
        target = self.zoom_target(w)
        if target is None:
            return False
        if isinstance(target, QWebEngineView) and is_claude(target.url()):
            return False            # claude.ai: per-pane zoom in the page (PANE_ZOOM_JS)
        d = event.angleDelta()
        delta = d.y() or d.x()
        key = target if isinstance(target, str) else "page"
        acc = self._wheel_acc.get(key, 0) + delta
        self._wheel_acc = {key: acc}            # a new target starts from zero
        steps = int(acc / 120)
        if steps == 0:
            return True
        self._wheel_acc[key] = acc - steps * 120
        if target == "tabs":
            set_ui_pt("tab", TAB_PT + steps, self)
        elif target == "bar":
            set_ui_pt("bar", BAR_PT + steps, self)
        else:
            self.zoom_page(steps, target)
        return True

    def reset_zoom_under_pointer(self):
        """Ctrl+0 (like cmdexplorer.py): the part under the pointer back to 100%.
        When that part is already at 100%, ask whether to reset every part."""
        if getattr(self, "_asking", False):
            return
        w = QApplication.widgetAt(QCursor.pos())
        target = self.zoom_target(w) if w is not None and w.window() is self else None
        if target == "tabs":
            if TAB_PT != BASE_PT:
                set_ui_pt("tab", BASE_PT, self)
            else:
                self.ask_reset_all()
            return
        if target == "bar":
            if BAR_PT != BASE_PT:
                set_ui_pt("bar", BASE_PT, self)
            else:
                self.ask_reset_all()
            return
        view = target if isinstance(target, QWebEngineView) else self.stack.currentWidget()
        if view is None:
            self.ask_reset_all()
            return
        if isinstance(target, QWebEngineView) and is_claude(view.url()):
            # The claude.ai pane under the pointer first, then the page zoom.
            pos = view.mapFromGlobal(QCursor.pos())
            f = view.zoomFactor() or 1.0
            js = ("window.__bwPaneZoom ? window.__bwPaneZoom.resetAt(%d, %d) : false"
                  % (int(pos.x() / f), int(pos.y() / f)))

            def done(reset):
                try:
                    if reset:
                        self.show_note("pane 100%")
                    else:
                        self.reset_page_or_ask(view)
                except RuntimeError:
                    pass

            view.page().runJavaScript(js, done)
            return
        self.reset_page_or_ask(view)

    def reset_page_or_ask(self, view):
        if abs(view.zoomFactor() - 1.0) > 0.001:
            self.zoom_page(0, view)
        else:
            self.ask_reset_all()

    def ask_reset_all(self):
        """Ctrl+0 on a part already at 100%: Yes / No to reset every part."""
        self._asking = True
        try:
            box = QMessageBox(self)
            box.setWindowTitle(RESET_TITLE)
            box.setText(RESET_TEXT)
            box.setIcon(QMessageBox.Icon.Question)
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            box.setEscapeButton(QMessageBox.StandardButton.No)
            yes = box.exec() == QMessageBox.StandardButton.Yes
        finally:
            self._asking = False
        if yes:
            reset_all_zoom(self)

    def apply_page_zoom(self, view):
        """Give a tab its site's remembered page zoom."""
        try:
            f = PAGE_ZOOM.get(zoom_key(view.url()), 1.0)
            if abs(view.zoomFactor() - f) > 0.001:
                view.setZoomFactor(f)
        except RuntimeError:
            pass

    def zoom_page(self, step, view=None):
        """Page zoom: step > 0 in, step < 0 out, 0 back to 100%. Remembered per site
        and applied to every open tab of that site."""
        view = view or self.stack.currentWidget()
        if view is None:
            return
        key = zoom_key(view.url())
        f = 1.0 if step == 0 else next_zoom(view.zoomFactor(), step)
        if f == 1.0:
            PAGE_ZOOM.pop(key, None)
        else:
            PAGE_ZOOM[key] = f
        view.setZoomFactor(f)
        for win in list(WINDOWS):
            try:
                for i in range(win.stack.count()):
                    other = win.stack.widget(i)
                    if other is not view and zoom_key(other.url()) == key:
                        win.apply_page_zoom(other)
            except RuntimeError:
                pass
        self.save_settings()
        self.show_note("page %d%%" % round(f * 100))

    def select_tab(self, n):
        row = self.tabs.count() - 1 if n == 9 else n - 1
        if 0 <= row < self.tabs.count():
            self.tabs.setCurrentRow(row)

    def reopen_tab(self):
        if self.closed_urls:
            self.add_tab(self.closed_urls.pop())

    def toggle_window_fullscreen(self):
        if self.fs:
            return
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def new_window(self):
        w = Browser(self.profile, self.settings_path, self.history)
        WINDOWS.append(w)
        w.show()
        blacken_title_bar(w)

    def show_find(self):
        self.find.show()
        self.relayout()
        self.find.setFocus()
        self.find.selectAll()

    def close_find(self):
        self.find.hide()
        self.relayout()
        view = self.stack.currentWidget()
        if view is not None:
            view.findText("")
            view.setFocus()

    def find_next(self):
        view = self.stack.currentWidget()
        if view is not None and self.find.text():
            view.findText(self.find.text())

    def reload_page(self):
        view = self.stack.currentWidget()
        if view is not None:
            view.reload()

    def hard_reload_page(self):
        view = self.stack.currentWidget()
        if view is not None:
            view.triggerPageAction(QWebEnginePage.WebAction.ReloadAndBypassCache)

    def install_colors_script(self):
        scripts = self.profile.scripts()
        for old in scripts.find("bw-colors"):
            scripts.remove(old)
        if self.text_color or self.hl_color or self.font_label:
            script = QWebEngineScript()
            script.setName("bw-colors")
            script.setSourceCode(colors_js(self.text_color, self.hl_color, self.font_css()))
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(False)
            scripts.insert(script)

    def font_css(self):
        return FONT_MAP.get(self.font_label) if self.font_label else None

    def apply_app_font(self):
        QApplication.instance().setStyleSheet(app_qss(self.font_css()))

    def apply_colors_all(self):
        self.install_colors_script()
        js = colors_js(self.text_color, self.hl_color, self.font_css())
        for i in range(self.stack.count()):
            self.stack.widget(i).page().runJavaScript(js)
        self.apply_app_font()
        self.save_settings()

    def open_colors(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("COLORS AND FONT")
        grid = QGridLayout(dlg)
        e_text = QLineEdit(self.text_color or "")
        e_text.setPlaceholderText("#rrggbb, blank = site default")
        e_hl = QLineEdit(self.hl_color or "")
        e_hl.setPlaceholderText("#rrggbb, blank = site default")
        prev_t = QLabel("Normal text")
        prev_h = QLabel("Highlighted text")
        status = QLabel("")
        e_font = QComboBox()
        e_font.addItems([name for name, _ in FONT_CHOICES])
        e_font.setCurrentIndex(
            [name for name, _ in FONT_CHOICES].index(self.font_label or FONT_CHOICES[0][0]))
        grid.addWidget(QLabel("font"), 0, 0)
        grid.addWidget(e_font, 0, 1)
        grid.addWidget(QLabel("font color"), 1, 0)
        grid.addWidget(e_text, 1, 1)
        grid.addWidget(QLabel("highlight color"), 2, 0)
        grid.addWidget(e_hl, 2, 1)
        grid.addWidget(prev_t, 3, 0, 1, 2)
        grid.addWidget(prev_h, 4, 0, 1, 2)
        grid.addWidget(status, 5, 0, 1, 2)

        def preview():
            t, h = valid_hex(e_text.text()), valid_hex(e_hl.text())
            prev_t.setStyleSheet("color: %s; background: #000000;" % (t or "#9a9a9a"))
            prev_h.setStyleSheet("color: %s; background: %s;" % (text_on(h) if h else "#9a9a9a", h or "#000000"))

        def apply():
            t_raw, h_raw = e_text.text().strip(), e_hl.text().strip()
            t = valid_hex(t_raw) if t_raw else None
            h = valid_hex(h_raw) if h_raw else None
            if (t_raw and not t) or (h_raw and not h):
                status.setText("use 6 hex digits, e.g. #c8c8c8")
                return
            self.text_color, self.hl_color = t, h
            name = e_font.currentText()
            self.font_label = None if FONT_MAP[name] is None else name
            self.apply_colors_all()
            dlg.accept()

        def clear():
            e_text.clear()
            e_hl.clear()

        e_text.textChanged.connect(preview)
        e_hl.textChanged.connect(preview)
        e_text.returnPressed.connect(apply)
        e_hl.returnPressed.connect(apply)
        preview()
        row = QHBoxLayout()
        for label, fn in (("apply", apply), ("clear", clear), ("close", dlg.reject)):
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        grid.addLayout(row, 6, 0, 1, 2)
        e_text.setFocus()
        dlg.exec()

    def toggle_effect(self):
        self.toggle_tab_color(self.tabs.currentRow())

    def toggle_tab_color(self, row):
        """Color mode for one tab: black and white effect off, icon in color.
        Called again, it returns the tab to black and white."""
        if row < 0 or row >= self.stack.count():
            return
        view = self.stack.widget(row)
        view._color = not getattr(view, "_color", False)
        view.page().runJavaScript(BW_SET_JS % ("true" if view._color else "false"))
        item = self.tabs.item(row)
        item.setData(ROLE_ICON, tab_icon(view))
        self.style_item(item)


def load_zoom_settings(data):
    """Zoom sizes from ui.json (shared by all windows)."""
    global TAB_PT, BAR_PT
    TAB_PT = clamp_pt(data.get("tab_pt", TAB_PT))
    BAR_PT = clamp_pt(data.get("bar_pt", BAR_PT))
    pz = data.get("page_zoom")
    if isinstance(pz, dict):
        PAGE_ZOOM.clear()
        for k, v in pz.items():
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if isinstance(k, str) and ZOOM_STEPS[0] <= v <= ZOOM_STEPS[-1] and v != 1.0:
                PAGE_ZOOM[k] = v


def set_ui_pt(which, pt, app=None):
    """Tab list ('tab') or address bar ('bar') text size for every window, remembered."""
    global TAB_PT, BAR_PT
    pt = clamp_pt(pt)
    if which == "tab":
        if pt == TAB_PT:
            return
        TAB_PT = pt
    else:
        if pt == BAR_PT:
            return
        BAR_PT = pt
    for w in list(WINDOWS):
        try:
            w.apply_ui_sizes()
        except RuntimeError:
            pass
    target = app or (WINDOWS[0] if WINDOWS else None)
    if target is not None:
        target.save_settings()
        target.show_note("%s size %d" % ("tab" if which == "tab" else "bar", pt))


def reset_all_zoom(app=None):
    """Every zoomable part back to 100% in all windows: tab list, address bar,
    page zoom of every open tab (and the remembered per-site zoom) and every
    claude.ai pane zoom."""
    global TAB_PT, BAR_PT
    TAB_PT = BAR_PT = BASE_PT
    PAGE_ZOOM.clear()
    for w in list(WINDOWS):
        try:
            w.apply_ui_sizes()
            for i in range(w.stack.count()):
                view = w.stack.widget(i)
                view.setZoomFactor(1.0)
                if is_claude(view.url()):
                    view.page().runJavaScript(
                        "window.__bwPaneZoom && window.__bwPaneZoom.resetAll();")
        except RuntimeError:
            pass
    target = app or (WINDOWS[0] if WINDOWS else None)
    if target is not None:
        target.save_settings()
        target.show_note("all zoom 100%")


def blacken_title_bar(window):
    """Windows 11: black title bar, border and gray title text.
    Windows 10 ignores the color attributes (dark mode only, not pure black)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = wintypes.HWND(int(window.winId()))
        dwm = ctypes.windll.dwmapi

        def set_attr(attr, value):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v))

        set_attr(20, 1)            # immersive dark mode
        set_attr(34, 0x000000)     # border color (COLORREF 0x00BBGGRR)
        set_attr(35, 0x000000)     # caption color
        set_attr(36, 0x00AAAAAA)   # title text color
    except Exception:
        pass


def main():
    global SESSION_PATH, SESSION_TIMER
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_QSS)
    wheel_router = CtrlWheel(app)       # Ctrl+wheel zoom by the part under the pointer
    app.installEventFilter(wheel_router)

    data_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ClaudeBWTabs")
    os.makedirs(data_dir, exist_ok=True)

    # PyQt6 aborts the whole program on an unhandled error inside a slot, which
    # looks like the window closing by itself. Log the error instead.
    def log_error(exc_type, exc, tb):
        try:
            import traceback
            with open(os.path.join(data_dir, "error.log"), "a", encoding="utf-8") as f:
                f.write("".join(traceback.format_exception(exc_type, exc, tb)) + "\n")
        except Exception:
            pass

    sys.excepthook = log_error

    profile = QWebEngineProfile("claude-bw-tabs", app)
    profile.setPersistentStoragePath(os.path.join(data_dir, "storage"))
    profile.setCachePath(os.path.join(data_dir, "cache"))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)

    script = QWebEngineScript()
    script.setName("bw-style")
    script.setSourceCode(INJECT_JS)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    profile.scripts().insert(script)
    install_pane_zoom(profile)

    history = History(os.path.join(data_dir, "history.json"))
    window = Browser(profile, os.path.join(data_dir, "ui.json"), history, start=False)
    WINDOWS.append(window)
    SESSION_PATH = os.path.join(data_dir, "session.json")
    SESSION_TIMER = QTimer(app)
    SESSION_TIMER.setSingleShot(True)
    SESSION_TIMER.timeout.connect(write_session)

    # Reopen the windows and tabs that were open at the last close; else start at home.
    restored = load_session(SESSION_PATH)
    if restored:
        for i, state in enumerate(restored):
            win = window
            if i:
                win = Browser(profile, os.path.join(data_dir, "ui.json"), history, start=False)
                WINDOWS.append(win)
            for url in state["tabs"]:
                win.add_tab(url)
            if 0 <= state.get("active", 0) < win.tabs.count():
                win.tabs.setCurrentRow(state.get("active", 0))
    else:
        window.add_tab(HOME)

    window.apply_app_font()
    profile.downloadRequested.connect(window.on_download)
    for win in list(WINDOWS):
        win.show()
        blacken_title_bar(win)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()