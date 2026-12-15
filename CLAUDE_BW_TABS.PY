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
Keys: Ctrl+T new tab, Ctrl+W close tab, Ctrl+L address bar,
      Ctrl+B pin / collapse tab list,
      Ctrl+Tab / Ctrl+Shift+Tab next / previous tab,
      Ctrl+Shift+B toggle the black and white effect on the current page,
      Ctrl+R or F5 reload, Ctrl+Shift+R reload bypassing the cache,
      Ctrl+F find on page, Ctrl+N new window, Ctrl+Shift+T reopen closed tab,
      Alt+Left / Alt+Right back / forward, Alt+Home home page,
      Ctrl+= / Ctrl+- / Ctrl+0 page zoom, F11 full screen,
      Ctrl+1 to Ctrl+9 select tab (9 = last), Ctrl+PgUp / Ctrl+PgDown tabs,
      Ctrl+Shift+K font, font color and highlight colors.

UNOFFICIAL basic browser: no extensions, bookmarks or sync. It keeps its own
login folder (ClaudeBWTabs), separate from claude_bw_browser.py, so both can
run at the same time and each needs its own first sign-in.
"""
import json
import os
import re
import sys
from urllib.parse import quote_plus

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

HOME = "https://claude.ai"
WINDOWS = []   # extra windows (Ctrl+N) are kept here so they are not garbage collected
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


ROLE_TITLE = Qt.ItemDataRole.UserRole
ROLE_ICON = Qt.ItemDataRole.UserRole + 1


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
        # Links that ask for a new window open as a new tab.
        return self.browser.add_tab(None).page()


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
    def __init__(self, profile, settings_path):
        super().__init__()
        self.profile = profile
        self.settings_path = settings_path
        self.pinned = DEFAULT_PINNED
        self.expanded_w = DEFAULT_W
        self.hover = False
        self.narrow = None
        self.fs = False
        self.text_color = None      # font color override (None: site default)
        self.hl_color = None        # selection / highlight color override
        self.font_label = None      # font choice name (None: default monospace)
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

        self.address.returnPressed.connect(self.navigate)
        self.tabs.currentRowChanged.connect(self.on_row_changed)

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
            ("Ctrl+=", lambda: self.zoom_page(1.1)),
            ("Ctrl+-", lambda: self.zoom_page(1 / 1.1)),
            ("Ctrl+0", lambda: self.zoom_page(None)),
            ("F11", self.toggle_window_fullscreen),
            ("Ctrl+PgDown", lambda: self.step_tab(1)),
            ("Ctrl+PgUp", lambda: self.step_tab(-1)),
            *[(f"Ctrl+{n}", lambda n=n: self.select_tab(n)) for n in range(1, 10)],
        ):
            QShortcut(QKeySequence(keys), self, activated=fn)

        self.find.returnPressed.connect(self.find_next)
        QShortcut(QKeySequence("Escape"), self.find, activated=self.close_find)

        self.install_colors_script()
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
        except Exception:
            pass

    def save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump({"pinned": self.pinned, "width": self.expanded_w,
                           "text": self.text_color, "hl": self.hl_color,
                           "font": self.font_label}, f)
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
            rail_w = COLLAPSED_W
            w = self.expanded_w if self.hover else COLLAPSED_W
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
        if obj is self.tabs or obj is self.tabs.viewport():
            t = event.type()
            if t == QEvent.Type.Enter and not self.pinned:
                self.hover = True
                self.relayout()
            elif t == QEvent.Type.Leave and not self.pinned:
                QTimer.singleShot(200, self.unhover)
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

    # ---- tab items ----
    def style_item(self, item):
        title = item.data(ROLE_TITLE) or "New tab"
        icon = item.data(ROLE_ICON)
        has_icon = icon is not None and not icon.isNull()
        item.setToolTip(title)
        item.setIcon(icon if has_icon else QIcon())
        item.setSizeHint(QSize(0, self.tabs.fontMetrics().height() + ROW_GAP_PX))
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
    def add_tab(self, url):
        view = QWebEngineView()
        page = Page(self.profile, view, self)
        view.setPage(page)
        item = QListWidgetItem()
        item.setData(ROLE_TITLE, "New tab")
        self.tabs.addItem(item)
        self.style_item(item)
        self.stack.addWidget(view)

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
                item.setData(ROLE_ICON, gray_icon(icon))
                self.style_item(item)
            except RuntimeError:
                pass

        def set_url(u):
            try:
                if self.stack.currentWidget() is view and not self.address.hasFocus():
                    self.address.setText(u.toString())
            except RuntimeError:
                pass

        page.titleChanged.connect(set_title)
        page.iconChanged.connect(set_icon)
        page.urlChanged.connect(set_url)
        if url:
            view.load(QUrl(url))
        self.tabs.setCurrentRow(self.tabs.count() - 1)
        return view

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

    # ---- address bar ----
    def navigate(self):
        view = self.stack.currentWidget()
        if view is not None and self.address.text().strip():
            view.load(resolve(self.address.text()))
            view.setFocus()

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

    def zoom_page(self, factor):
        view = self.stack.currentWidget()
        if view is None:
            return
        if factor is None:
            view.setZoomFactor(1.0)
        else:
            view.setZoomFactor(max(0.25, min(5.0, view.zoomFactor() * factor)))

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
        w = Browser(self.profile, self.settings_path)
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
        view = self.stack.currentWidget()
        if view is not None:
            view.page().runJavaScript(TOGGLE_JS)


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
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_QSS)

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

    window = Browser(profile, os.path.join(data_dir, "ui.json"))
    window.apply_app_font()
    profile.downloadRequested.connect(window.on_download)
    window.show()
    blacken_title_bar(window)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()