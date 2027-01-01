---
name: dev-environment
description: "Isolating Lumara dev and test runs from real customer data, plus Windows, Tkinter, and packaging traps"
type: environment
updated: 2026-12-31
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
- **Tkinter tests:** Create one hidden root per test and destroy it afterwards. Keep logic in presenters so most tests need no window.
- **SQLite location:** WAL mode does not work on network drives. Keep the database on a local disk until the remote database milestones.

**Why:** Lumara handles private customer records and can send real email and SMS, so a careless test run could expose data or contact a client.
**How to apply:** Follow before running the app, writing tests, or building the `.exe`. Related: [[domain-rules]].
