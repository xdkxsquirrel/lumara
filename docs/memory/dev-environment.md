---
name: dev-environment
description: "Isolating Lumara dev and test runs from real customer data, plus Windows, Tkinter, and packaging traps"
type: environment
updated: 2027-01-01
---

- **Live data isolation:** Set `LUMARA_DATA_DIR` to a scratch folder (for example `.scratch/dev-data`) for every dev run. `tests/conftest.py` does this for every test and every program that a test starts. Never open the real `%LOCALAPPDATA%\Lumara\` data from a test.
- **No real messages:** Keep Dry-Run mode on in development. Tests use placeholder contacts such as `client@example.com` and fake mail and SMS adapters.
- **Public repository:** Never commit databases, vault files, generated PDFs, exports, or screenshots that contain customer data.
- **PowerShell 5.1:** Do not chain commands with `&&`. Run them one at a time and check `$LASTEXITCODE -eq 0`.
- **PowerShell lists:** Write `@(Get-Content ...)` when the result is counted or looped over by index. PowerShell 5.1 returns plain text for a one-line file and nothing for an empty one, and `.Count` then fails in strict mode.
- **Writable folders:** Write and delete a small file to find out whether a folder is writable. On Windows, `os.access` says yes for write-protected folders.
- **Files in use:** `os.replace` and `rename` fail on Windows while another program has the file open, and the temporary file stays behind. Delete it and report the error.
- **Files that two programs write to:** Python's append mode loses lines on Windows, because it moves to the end and writes in two steps. In a test, two programs lost 205 of 800 lines. Open the file with `_open_for_append` in `log_files.py`, which lost none.
- **Rotating logs:** Python's `RotatingFileHandler` deletes older files while another program has the log open. Use `LogFileHandler`, which renames the current file first.
- **Files edited in Notepad:** Read them as `utf-8-sig`. Notepad can add a marker at the start, and plain `utf-8` then makes valid JSON look damaged.
- **CI on Windows:** Put one command in each workflow step. A PowerShell step reports only its last command's exit code, so an earlier failure in the same step is hidden.
- **Console encoding:** Use `python -X utf8` when a script prints non-ASCII text to a Windows console.
- **Tkinter tests:** Use the `tk_root` fixture. It gives a hidden window at the full screen resolution and cleans up after the test. Keep logic in presenters so most tests need no window.
- **Keyboard tests:** `tk_root` opens its windows on a hidden desktop (`tests/hidden_desktop.py`), so a test can use `focus_force` without taking the keyboard from the user or from another test run. A program that a test starts is not on that desktop.
- **Opening a window after another one has closed:** Wait a moment with `after(1, ...)`. Windows moves the keyboard focus a little later, and a window that is already open by then gets no key at all. `ErrorReporter` does this for messages.
- **Open list of a Combobox:** `grab_current()` and `focus_get()` fail with `KeyError: 'popdown'` while it is open, so ask Tk with `root.tk.call`. When the list closes, it takes the keyboard focus and all clicks back to its field.
- **Tkinter colors:** A theme that `theme_create` makes from `clam` gets its shapes but not its settings. Every color that is missing becomes a beige that is built into Tk, and `lookup` only returns an empty text. Set all colors in `ui/styles.py`. `tests/test_theme.py` compares pictures of both themes to find a missing one.
- **Pictures of a window:** Without `use_full_resolution()`, Windows blurs a window on a screen with 125% scaling. A test that reads pixels then misses thin lines. Tk also cuts a window off at the size of the screen, and the one on GitHub is small. Open the window with `show_unseen` in `tests/window_pixels.py`, which takes care of this.
- **Theme changes:** Tk does not send `<<ThemeChanged>>` to a widget that was never shown, such as a page in a tab that nobody has opened. A widget that draws with its own colors must also draw after `<Map>`.
- **Screen scale in a test:** `tk scaling` stays changed for every later window of the same program. Use the `set_scale` fixture, which puts it back. Without it, tests passed alone and failed together. Tk also rounds the scale, and by more on a small screen: 150% is really 149.7% on GitHub. Calculate with `winfo_fpixels("1i") / 96` afterwards, and not with the scale that was asked for.
- **Margins of the tabs:** Give `tabmargins` in whole pixels. Tk 8.6.12, which comes with Python 3.11, ignores all four if one is written like `"3p"`. Newer versions accept it, so only the Python 3.11 check on GitHub found this.
- **Dialogs and the keyboard focus:** Call `transient` for every dialog. Windows otherwise does not return the focus to the main window when the dialog closes.
- **Window numbers:** The number from `wm_frame()` changes when a window becomes a dialog or gets a fixed size, and Windows then forgets its dark title bar. Ask for the number each time, and never store it.
- **Selecting a tab:** The keyboard focus stays in the page that is hidden now, and keys still change its fields. Move the focus after every switch. `<<NotebookTabChanged>>` also arrives only with the next event, so do not rely on it in the same function.
- **Ctrl with a letter:** Bind `<Control-w>` and also `<Control-Lock-W>`. With Caps Lock, Windows reports the capital letter, and the first one does not fit. `event_generate` cannot produce this, so `tests/test_record_tabs.py` sends the message of Windows.
- **Errors in a test window:** Tkinter only prints an error in a click or a key press, and the test still passes. Collect them with `report_callback_exception`, as the `desk` fixture in `tests/test_record_tabs.py` does.
- **Missing Tk files in tests:** Do not run pytest with `--capture=fd`, which is its default. Tk then sometimes does not find its own files ("Can't find a usable tk.tcl"), on GitHub and on a developer's computer: 21 of 216 runs of the start tests failed, and none of 192 with `--capture=sys`. `pyproject.toml` sets this. Lumara itself is not affected.
- **A test that hangs:** The main loop of Tk ends only when every main window of the program is closed. A test that fails with an open window can therefore stop a later one forever. Close each window also after an error. pytest ends a run after a test has worked for two minutes, and names the test.
- **Icons of a window:** Do not use `iconbitmap` of Tk. It always takes 16 and 32 pixels, and Windows enlarges them on a screen above 100%, so they look blurry. `show_icon` in `adapters/runtime/display.py` takes the sizes that Windows asks for. `wm_frame()` of a new window is the area inside the frame, and the frame exists only after `withdraw()` and `update_idletasks()`.
- **Pictures in a test:** Compare the pixels of a PNG file, and never its bytes. Python 3.14 packs them differently from older versions.
- **Warnings during the smoke test:** A line with WARNING in the log fails `--headless-smoke`. Use this level only for something that a new and complete copy never has.
- **Time limit of the smoke test:** Python has only one timer in `faulthandler`. A test that runs `--headless-smoke` inside pytest replaces the two-minute limit of pytest with the one of Lumara, which ends the whole run after a minute. Start a smoke test that may hang with `run_script`.
- **Programs without a console:** `sys.stdout` and `sys.stderr` are `None` in `pythonw.exe` and in the finished `.exe`. `print` and `argparse` accept this, and a call such as `sys.stderr.write` fails. Write with `print`.
- **Testing `Lumara.exe`:** Use `scripts/smoke-exe.ps1`. PowerShell does not wait for a program without a console, and `$LASTEXITCODE` keeps its old value, so a direct call always looks successful.
- **Stopping `Lumara.exe`:** It consists of two processes. Stop only the second one, and wait for the first. It then deletes the 27 MB that it has unpacked into the temporary folder. If only the first one is stopped, these files stay behind, and the second one keeps running.
- **Crash before Lumara starts:** PyInstaller shows a message box in that case, for example when a module is missing in the `.exe`. Nobody can close it in an automatic test, so the script stops the program after two minutes.
- **Checks of `Lumara.exe`:** Add them to `tests/exe_checks.py`, and start the program with `RunningExe` in `tests/running_exe.py`. It gives the program only the variables of the check, so the real data folder stays closed, and it ends every process that the program has started. Build first, because the checks use whatever is in `dist`.
- **Programs on the hidden desktop:** A program that a test starts opens its windows on the normal desktop, unless `CreateProcessW` gets the name of another one. `subprocess` cannot do this. On a hidden desktop, Windows adds two visible windows without a size to each program, so count only windows with a size.
- **Searching for a program:** Without the variable `PATHEXT`, `where.exe` finds nothing at all. Look for `cmd` too before a check relies on "not found".
- **Work in the background:** Use `WorkerController` in `ui/worker.py`, never `ThreadPoolExecutor`. Python waits for the threads of an executor, so a stuck job would keep Lumara running after its window has closed.
- **Calculating during a job:** Every call to Tk gives up Python's lock and must then wait for a job that calculates in Python. Windows rounds `sys.setswitchinterval` down to whole milliseconds and then waits up to 15 of them, so only a value below 0.001 helps. `app.py` sets it. Before that, Settings needed 246 milliseconds to open during a job, and now 4. A test or script that measures a window without `app.main` must set it too.
- **Starting Lumara in a test:** Pass `on_ready=close_window` to `app.main`, and use the `hidden_desktop` fixture. Start a separate program with `run_script` in `tests/real_starts.py`. `tests/conftest.py` replaces the message box of Windows, and fails a test that leaves a window open for 20 seconds.
- **SQLite location:** WAL mode does not work on network drives. Keep the database on a local disk until the remote database milestones.
- **SQLite transactions:** Use `Database` in `adapters/database/connection.py`, never `create_engine` or `sqlite3.connect` directly. With the default settings, tables from a failed transaction stay behind. With a plain `BEGIN`, a read followed by a write fails at once when another window has saved in between.
- **SQLite on a full disk:** SQLite undoes the whole transaction by itself. Code that handles the error and goes on would save its later changes without the earlier ones, and get no error. `Database` refuses everything after that point.
- **SQLite start:** `PRAGMA journal_mode = WAL` can fail at once while another window uses a new file, even with a busy timeout. In a test, 3 of 48 windows that opened a new file together failed. Repeat it for a few seconds.
- **SQLite column types:** Use only the types in `adapters/database/columns.py`, `Text`, and `Integer`. On SQLite, SQLAlchemy's `DateTime(timezone=True)` drops the time zone, `Uuid` leaves out the hyphens, and a strict table refuses most other types.
- **Replacing a SQLite table:** With `foreign_keys = ON`, dropping the old table deletes every record linked to it. SQLite ignores the setting inside a transaction. Write such a change as an `Upgrade`, because `upgrade_database` turns the setting off first and checks all links at the end.
- **Files of other programs:** Opening a SQLite file in WAL mode already changes it. Use `Access.LOOK` to find out what a file is.
- **Times in an upgrade step:** SQLite's `CURRENT_TIMESTAMP` writes `2026-07-01 18:00:00`, which Lumara refuses to read because it sorts wrongly among its own times. Save a time through `UtcTimestamp`.
- **SQLite error messages:** SQLAlchemy repeats the saved values in its errors unless `hide_parameters=True` is set.
- **SQLite copies:** Copying only `lumara.db` while Lumara is open loses data, because the newest changes are still in `lumara.db-wal`. Use SQLite's own backup function.

**Why:** Lumara handles private customer records and can send real email and SMS, so a careless test run could expose data or contact a client.
**How to apply:** Follow before running the app, writing tests, or building the `.exe`. Related: [[domain-rules]].
