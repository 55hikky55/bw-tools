# bw-tools

Two black-and-white Windows tools, styled like a command prompt: no icons, Consolas-style text, black background.

- **cmdexplorer.py**: a file explorer built with Tkinter (Python's built-in GUI library), with a built-in Markdown and text editor that docks beside the file list.
- **claude_bw_tabs.py**: a tabbed web browser built with PyQt6 and QtWebEngine. It opens claude.ai first.

Both are single files. Both were written for Windows 11.

## First-time setup (no GitHub or Python experience needed)

These steps use Microsoft Edge and PowerShell, both built into Windows.

1. **Download the files.** In Edge, open https://github.com/55hikky55/bw-tools. Select the green **Code** button, then **Download ZIP**. Edge saves `bw-tools-main.zip` to the Downloads folder.
2. **Unzip them to a folder of their own.** Open the Downloads folder, right-click `bw-tools-main.zip` and choose **Extract All...**. Set the destination to `C:\bw-tools` and select **Extract**. If Windows creates `C:\bw-tools\bw-tools-main`, move the files in it up into `C:\bw-tools`. The folder should hold `CMDEXPLORER.PY`, `CLAUDE_BW_TABS.PY`, `CMDEXPLORER.BAT` and `CLAUDE_BW_TABS.BAT` (Windows treats capital and small letters in file names the same).
3. **Install Python.** In Edge, open https://www.python.org/downloads/ and select the **Download Python** button for Windows. Run the downloaded installer. On its first screen, tick **Add python.exe to PATH**, then select **Install Now**.
4. **Check Python.** Open the Start menu, type `PowerShell` and open **Windows PowerShell**. Type `python --version` and press Enter. It should print a version number such as `Python 3.13.1`. If it opens the Microsoft Store instead, run the installer again, choose **Modify** and make sure **Add Python to environment variables** is ticked.
5. **Install the extra parts.** In the same PowerShell window, run the two `pip install` lines under Install below. Each one prints `Successfully installed ...` at the end.
6. **Start a tool.** Double-click `CMDEXPLORER.BAT` to start the file explorer, or `CLAUDE_BW_TABS.BAT` to start the browser. The first time, claude_bw_tabs asks for a claude.ai sign-in; it remembers it after that.

The two .bat files are launchers. Each one finds Python, checks that the parts from step 5 are installed, and starts its script with no console window. If something is missing, a window opens that says what to install, and stays open until a key is pressed. Keep each .bat file in the same folder as its .py file; the folder itself can be anywhere. To start a tool from the desktop, right-click its .bat file and choose **Send to** > **Desktop (create shortcut)** (on Windows 11, choose **Show more options** first).

To start a tool from PowerShell instead:

```
cd C:\bw-tools
python cmdexplorer.py
```

For the browser, use `python claude_bw_tabs.py` instead.

To update later, repeat steps 1 and 2 and replace the .py and .bat files. Settings are kept elsewhere (see Settings and data), so they are not lost.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer from python.org. Tick "Add python.exe to PATH" during install. Tkinter is included with the python.org installer.

## Install

Open PowerShell and run:

```
pip install send2trash
pip install PyQt6 PyQt6-WebEngine
```

`send2trash` is needed only for cmdexplorer.py (Delete sends files to the Recycle Bin). `PyQt6` and `PyQt6-WebEngine` are needed only for claude_bw_tabs.py.

Optional for cmdexplorer.py:

```
pip install tkinterdnd2
pip install Pillow
```

`tkinterdnd2` turns on dragging files out to other programs. `Pillow` lets the preview pane show image types other than PNG and GIF.

## Run

Double-click `CMDEXPLORER.BAT` or `CLAUDE_BW_TABS.BAT`, or run from PowerShell:

```
python cmdexplorer.py
python claude_bw_tabs.py
```

To open the explorer in a folder, pass the folder path: `python cmdexplorer.py "C:\Users\you\Documents"`.

## Settings and data

- cmdexplorer.py saves colors, fonts and text sizes to `%LOCALAPPDATA%\cmdexplorer\colors.json`. Open tabs, pinned Quick access folders, recent folders, Open with choices and per-item styles are kept in the same folder. The editor's settings and open files are kept in `%USERPROFILE%\.bw_md_editor_v2.json` and `%USERPROFILE%\.bw_md_editor_session.json`.
- claude_bw_tabs.py keeps its login, cache and settings in `%LOCALAPPDATA%\ClaudeBWTabs`: `ui.json` (zoom and sizes), `session.json` (windows and tabs open at the last close, reopened at launch) and `history.json` (address bar history). Errors are written to `error.log` in the same folder.

## cmdexplorer.py

### Features

- **Tabs**: a tab column on the left. Collapsed, it shows each tab's first letter; hover to expand it, or pin it open with Ctrl+B. Drag a tab to reorder it, drag it out to open a new window, or drop it on another window's tab column to move it there. The tab that is showing is highlighted.
- **Folder tree**: Quick access, Recent (right-click Recent to set how many show, 0 to 100), drives and Network. Network starts empty: add network folders to `NET_PATHS` near the top of CMDEXPLORER.PY, for example `NET_PATHS = [r"\\fileserver"]`. Drag files from the list onto a folder in the tree to move them (same drive) or copy them (another drive).
- **Selection**: selected files and folders are highlighted in the file list and the folder tree, by click or arrow keys.
- **Columns**: right-click a column heading (Name, Date modified, Type, Size) to show or hide columns.
- **Open with**: right-click a file > Open with: a recent program, any .exe, or the Windows "How do you want to open this?" dialog. Right-click a folder > Open cmd here.
- **Preview pane** (toolbar P or Ctrl+Shift+P): the selected file's text, image or details.
- **Editor**: .py, .txt and .md files open in the built-in editor, docked beside the file list (toolbar E: dock left, right, top or bottom, Editor only, FE only). It has its own tabs, line numbers, Markdown highlighting, word wrap and an MD view window that shows the rendered Markdown. The editor tab of the file that is showing is highlighted.
- **Item style**: right-click a tab, a folder or file in the tree, or a file in the list > Font color / Font changes only that item.
- **Zoom by area**: Ctrl+mouse wheel zooms the area under the pointer: file list, Date modified column (width), folder tree and toolbar, Explorer tab column, editor tab column, editor text, or MD view. Both collapsed tab columns share one width that always fits the first letter at the current size.
- **Ctrl+0**: returns the area under the pointer (else the one last clicked) to 100%. Pressed again on an area already at 100%, it asks "Reset zoom for all sections to 100%?" (Yes / No, default No); Yes returns every area to 100%.
- **Alt letters**: press and release Alt to show a letter on each toolbar button, then press the letter. Holding Alt and pressing the letter also works: Alt+T folder tree, B back, F forward, U up, H hidden files, N new tab, P preview, L collapse tree, C colours and font, E dock the editor.
- **Mouse**: back and forward side buttons step through folder history.

### Shortcuts

| Key | Action |
| --- | --- |
| Ctrl+C / Ctrl+X / Ctrl+V | Copy, cut, paste |
| Ctrl+Z | Undo last copy, move, delete, rename or new item |
| Delete | Send to Recycle Bin |
| Shift+Delete | Delete permanently |
| F2 | Rename |
| Ctrl+Shift+N | New folder |
| Ctrl+Shift+C | Copy path |
| Ctrl+Shift+P | Show or hide the preview pane |
| Alt+Enter | Properties |
| Ctrl+A | Select all |
| Ctrl+H or Ctrl+> | Show or hide hidden files |
| Ctrl+T / Ctrl+W | New tab / close tab |
| Ctrl+Tab / Ctrl+Shift+Tab | Next / previous tab of the area under the pointer (folder tabs or editor tabs), wrapping at the ends |
| Ctrl+B | Pin or collapse the tab column under the pointer |
| Ctrl+L, Alt+D or F4 | Focus address bar |
| Ctrl+F or Ctrl+E | Focus search box |
| Alt+Left / Alt+Right / Alt+Up | Back / forward / up one folder |
| F5 or Ctrl+R | Refresh |
| Ctrl+mouse wheel | Zoom the area under the pointer |
| Ctrl+0 | Area under the pointer to 100%; again at 100% offers to reset all areas |

### Editor shortcuts (with the cursor in the editor)

| Key | Action |
| --- | --- |
| Ctrl+N | New editor tab |
| Ctrl+Shift+N | New editor window |
| Ctrl+O | Open file |
| Ctrl+S / Ctrl+Shift+S | Save / save as |
| Ctrl+W | Close editor tab |
| Ctrl+= / Ctrl+- | Editor text size up / down |
| Ctrl+Shift+K, Ctrl+Shift+F or F1 | COLOURS AND FONT |
| F11 / Esc | Editor full screen / leave full screen |

The editor's ≡ menu also has Word wrap, Soft wrap, Highlight markdown, Recent files and Hide editor.

### Colours and font

The C button on the toolbar (or Ctrl+Shift+K in the editor) opens COLOURS AND FONT. Pick an element from the Elements list (Explorer: text, folder pane, tabs, menus, dividers, scrollbar; Editor: text, line numbers, tabs, menu, header, MD view code blocks, border, scrollbar; Colours window). Each text element has font, size, font color, highlighted font color, highlight color and background color; fields that do not apply to an element are greyed out. Explorer: text > highlight color colors selected files and folders. Editor: text > highlight color colors selected text in the editor and MD view. Editor: tabs > highlight color colors the tab of the file that is showing. Fonts: Consolas, Cascadia Mono, Courier New, Lucida Console, Century Gothic.

## claude_bw_tabs.py

### Features

- **Tab list** (like Edge vertical tabs): collapsed by default to a narrow strip with each tab's icon or first letter; hover to expand it over the page, or pin it open with Ctrl+B and drag its right edge to resize. The strip widens and narrows with the tab text size.
- **Mouse**: middle-click a tab to close it. Middle-click a link to open it in a background tab. Right-click a tab to turn the black-and-white effect off for that tab (page and icon in color); right-click again to turn it back on.
- **Windows**: drag a tab out of the tab list to open it in its own window, or onto another window to move it there. The tab keeps its page; a window whose last tab moves out closes.
- **Open tabs**: the windows and tabs open at the last close are reopened at launch.
- **Address bar**: takes a web address or, if the text is not an address, searches Google. Typing suggests matches from history; the best match is filled in and selected. Tab keeps it, Enter goes, Backspace removes it, Esc closes the list.
- **Zoom by area**: Ctrl+mouse wheel over the tab list zooms tab text and icons; over the address bar, find bar or suggestion list zooms their text; over a claude.ai pane (sidebar, chat, artifacts) zooms only that pane; over any other page changes page zoom (25% to 500%). Page zoom is remembered per site. A small note in the lower right shows the new size.
- **Ctrl+0**: returns the area under the pointer to 100%. Pressed again on an area already at 100%, it asks "Reset zoom for all sections to 100%?" (Yes / No, default No); Yes returns the tab list, address bar, every tab's page zoom, every remembered site zoom and every claude.ai pane zoom to 100%, in all windows.

### Shortcuts

| Key | Action |
| --- | --- |
| Ctrl+T / Ctrl+W | New tab / close tab (middle-click also closes a tab) |
| Ctrl+N | New window |
| Ctrl+Shift+T | Reopen closed tab |
| Ctrl+L | Focus address bar |
| Ctrl+Tab / Ctrl+Shift+Tab | Next / previous tab |
| Ctrl+PgDown / Ctrl+PgUp | Next / previous tab |
| Ctrl+1 to Ctrl+9 | Select tab (9 = last tab) |
| Ctrl+B | Pin or collapse the tab list |
| Ctrl+F | Find on page (Esc closes) |
| Ctrl+R or F5 | Reload |
| Ctrl+Shift+R | Reload, bypassing cache |
| Alt+Left / Alt+Right | Back / forward |
| Alt+Home | Home page |
| Ctrl+= or Ctrl++ / Ctrl+- or Ctrl+_ | Page zoom in / out |
| Ctrl+mouse wheel | Zoom the area under the pointer |
| Ctrl+0 | Area under the pointer to 100%; again at 100% offers to reset all areas |
| F11 | Full screen |
| Ctrl+Shift+B | Toggle the black-and-white effect for the current tab (same as right-click) |
| Ctrl+Shift+K | COLORS AND FONT: font, font color, highlight color |

COLORS AND FONT fonts: Default (monospace), Consolas, Cascadia Mono, Courier New, Lucida Console, Century Gothic.

## Limits

- Not a full browser: no extensions, bookmarks, history page, downloads list, sync or printing.
- When reporting a problem, include the exact error text (for claude_bw_tabs.py, from `error.log`).

## License

MIT. See [LICENSE](LICENSE).
