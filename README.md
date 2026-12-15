# bw-tools

Two black-and-white Windows tools, styled like a command prompt: no icons, Consolas-style text, black background.

- **cmdexplorer.py**: a file explorer built with Tkinter (Python's built-in GUI library).
- **claude_bw_tabs.py**: a tabbed web browser built with PyQt6 and QtWebEngine. It opens claude.ai first.

Both are single files. Both were written for Windows 11 and are not tested on other systems.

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

## Run

```
python cmdexplorer.py
python claude_bw_tabs.py
```

To open the explorer in a folder, pass the folder path: `python cmdexplorer.py "C:\Users\you\Documents"`.

## Settings and data

- cmdexplorer.py saves colors, font and text size to `%LOCALAPPDATA%\cmdexplorer\colors.json`.
- claude_bw_tabs.py keeps its login, cache and settings in `%LOCALAPPDATA%\ClaudeBWTabs`. Errors are written to `error.log` in the same folder.

## cmdexplorer.py shortcuts

| Key | Action |
| --- | --- |
| Ctrl+C / Ctrl+X / Ctrl+V | Copy, cut, paste |
| Ctrl+Z | Undo last copy, move, delete, rename or new item |
| Delete | Send to Recycle Bin |
| Shift+Delete | Delete permanently |
| F2 | Rename |
| Ctrl+Shift+N | New folder |
| Ctrl+Shift+C | Copy path |
| Alt+Enter | Properties |
| Ctrl+A | Select all |
| Ctrl+H or Ctrl+> | Show or hide hidden files |
| Ctrl+T / Ctrl+W | New tab / close tab |
| Ctrl+L, Alt+D or F4 | Focus address bar |
| Ctrl+F or Ctrl+E | Focus search box |
| Alt+Left / Alt+Right / Alt+Up | Back / forward / up one folder |
| F5 or Ctrl+R | Refresh |
| Ctrl+mouse wheel | Text size (Ctrl+0 resets) |

The C button on the toolbar opens COLORS AND FONT: font, font color, highlight color, and apply, reset and close.

## claude_bw_tabs.py shortcuts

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
| Ctrl+F | Find on page |
| Ctrl+R or F5 | Reload |
| Ctrl+Shift+R | Reload, bypassing cache |
| Alt+Left / Alt+Right | Back / forward |
| Alt+Home | Home page |
| Ctrl+= / Ctrl+- / Ctrl+0 | Page zoom in / out / reset |
| F11 | Full screen |
| Ctrl+Shift+B | Toggle the black-and-white effect on the page |
| Ctrl+Shift+K | COLORS AND FONT: font, font color, highlight color |

The address bar takes a web address or, if the text is not an address, searches Google.

## Limits

- Not a full browser: no extensions, bookmarks, history, downloads list, sync or printing.
- Not tested on Windows yet. Report problems with the exact error text.

## License

No license is set yet. Add one before relying on reuse rights (MIT is a common choice for small tools).
