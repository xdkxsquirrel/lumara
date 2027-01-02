# PROGRESS.md — Architectural & Interface Log

Append-only log of completed tasks, architectural decisions, public interfaces, and build/verification conventions for downstream agents and contributors.

> **How to use:** Read this file at the start of every session before editing code. At the end of every completed task, append one concise entry under **Task Log** — never rewrite historical entries except to correct factual errors.

---

## Architecture Overview

* **Status:** Milestone 1 (Project Scaffold), Milestone 2 (Paths, Settings & Logs), Milestone 3 (Local Database), Milestone 4 (Application Window), and Milestone 5 (Standalone `.exe`) are built, and with them Phase 1 (Foundation). `Lumara.exe` opens the window with Home and Settings. No customer features exist yet.
* **Core Domain (`src/lumara/engine`):** Customer, case, document, questionnaire, and notification rules plus the `Protocol` ports they depend on. No GUI, SQL, network, or PDF imports.
* **Adapters (`src/lumara/adapters`):** Implementations of engine ports: database, file vault, mail, SMS, PDF, and credential storage.
* **Desktop UI (`src/lumara/ui`):** Tkinter / `ttk` views that call engine services through a background worker.
* **Composition Root (`src/lumara/app.py`):** Resolves paths, wires adapters into services, and handles the command-line options. The checks of `--headless-smoke` are in `src/lumara/smoke.py`.
* **Tests (`tests`):** Automated unit, boundary, golden-answer, and architectural isolation suites.

## Build & Verification Conventions

* Install / Configure: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`
* Build: `.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec`
* Test: `.venv\Scripts\python.exe -m pytest -v`
* Lint / Static Analysis: `.venv\Scripts\python.exe -m ruff check src tests`, `.venv\Scripts\python.exe -m ruff format --check src tests`, `.venv\Scripts\python.exe -m mypy src`
* Boundary Check: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-boundary.ps1` (or `./scripts/check-boundary.sh`)

---

## Task Log

<!--
### Issue #<N> — <Short descriptive title>
* **Date:** YYYY-MM-DD
* **Changes:**
  * Concise bullet summarizing files added/modified and behavior implemented.
  * Concise bullet summarizing tests and edge cases verified.
* **Public Interfaces / Targets Available:**
  * `module::symbol` or CLI/API/build target introduced for downstream tasks.
-->

### Task 000 — Initialize AI_Default workflow template
* **Date:** 2026-12-31
* **Changes:**
  * Bootstrapped repository with `AGENTS.md`, `CLAUDE.md`, `PROGRESS.md`, `docs/memory/`, `docs/adr/`, `.agents/skills/`, `.github/` templates, and boundary/health verification scripts.
* **Public Interfaces / Targets Available:**
  * `scripts/check-workflow-health.{ps1,sh}`
  * `scripts/check-boundary.{ps1,sh}`
  * `scripts/setup-github-labels.{ps1,sh}`

### Process Bootstrap — Product specification and milestone plan
* **Date:** 2026-12-31
* **Changes:**
  * Configured the imported workflow for Lumara: commands, paths, boundary rules, memory notes, and ignore rules for customer data.
  * Wrote `README.md` (product specification) and `MILESTONES.md` (ordered epics).
* **Public Interfaces / Targets Available:**
  * None yet. Package scaffolding is Milestone 1 (`epic:project-scaffold`).

### Issue #1 — Installable lumara package and Python tool configuration
* **Date:** 2026-12-31
* **Changes:**
  * Added `pyproject.toml` with the `dev` extra and the Ruff, Mypy, and Pytest settings. Any warning during a test run fails the run.
  * Added the `lumara` package with empty `engine`, `adapters`, and `ui` layers. Each docstring states what the layer may contain.
  * Added `.gitattributes` so Bash scripts keep LF line endings on Windows.
  * Added `tests/test_package_bootstrap.py`: version format, installed version against source version, and layer imports.
* **Public Interfaces / Targets Available:**
  * `lumara.__version__`, the only place the version is written. Run the install command again after changing it.
  * Install command: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`

### Issue #2 — Windows Python quality gates in CI
* **Date:** 2026-12-31
* **Changes:**
  * Added the `python-quality` job to `.github/workflows/ci.yml`. It runs lint, format, types, tests, and the boundary check on Windows with Python 3.11 and 3.14.
  * Updated the GitHub actions to versions that no longer cause the Node.js 20 warning, and removed the job templates for other languages.
  * Added `tests/test_ci_workflow.py`. It fails when a gate is removed, commented out, moved to another job, or joined with another command, and when the oldest tested Python differs from `requires-python`.
* **Public Interfaces / Targets Available:**
  * CI job `python-quality`. To add a gate, give it its own step and add the command to `GATE_COMMANDS` in `tests/test_ci_workflow.py`.

### Issue #3 — `python -m lumara` entry point
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/app.py`, the composition root, with the `--version` option. Starting without options prints the help text until Milestone 4 adds the window.
  * Added `src/lumara/__main__.py`, which passes the exit code from `main` to the system.
  * Added `tests/test_app_cli.py`: version, help, unknown option, exit code, and a launch from another folder.
* **Public Interfaces / Targets Available:**
  * `lumara.app.main(argv) -> int`, `lumara.app.build_parser()`, `lumara.app.EXIT_OK`
  * `.venv\Scripts\python.exe -m lumara --version`

### Issue #4 — Guardrails for code size, nesting, and frozen records
* **Date:** 2026-12-31
* **Changes:**
  * Added `tests/shape_checks.py` with five checks on `src/lumara`: function size, nesting, module size, the annotations import, and frozen engine dataclasses.
  * Added `tests/test_architecture_guardrails.py`. It checks the real package and plants violations at and just over each limit.
* **Public Interfaces / Targets Available:**
  * `shape_checks.find_shape_violations(package_root) -> list[str]`. It raises `ValueError` when the folder holds no Python files.
  * `shape_checks.load_module(path, package_root) -> SourceModule` for other checks that read parsed source.

### Issue #5 — Guardrails for imports between layers
* **Date:** 2026-12-31
* **Changes:**
  * Added `tests/layer_checks.py`. It reads parsed code and checks relative, multi-line, conditional, and dynamic imports, which `scripts/check-boundary` can miss.
  * The engine may use only the standard library. Only `app.py` may import `lumara.adapters`.
  * Extended `tests/test_architecture_guardrails.py` with planted imports for every layer, and a test that keeps these rules in step with `.ai/boundary-rules.json`.
* **Public Interfaces / Targets Available:**
  * `layer_checks.LAYER_RULES`. A new folder or file directly under `src/lumara/` needs an entry, or the tests fail.
  * `layer_checks.ENGINE_ALLOWED_THIRD_PARTY`. An outside package in the engine needs an entry and a reason.
  * `layer_checks.find_layer_violations(package_root) -> list[str]` and `shape_checks.load_package(package_root)`

### Issue #6 — Planted violations for Ruff, Mypy, and the boundary script
* **Date:** 2026-12-31
* **Changes:**
  * Added `tests/test_quality_gates.py`. It breaks each selected Ruff rule, three Mypy rules, and each boundary pattern on purpose, and checks that the tool reports it.
  * Complexity, parameter, and branch limits are tested at the limit and one over.
  * Fixed `scripts/check-boundary.ps1`, which stopped with an error on empty and one-line files.
* **Public Interfaces / Targets Available:**
  * `RUFF_SAMPLES` and `BOUNDARY_SAMPLES` in `tests/test_quality_gates.py`. A new Ruff rule or boundary pattern needs a sample there, or the tests fail.

### Issue #13 — Data and asset folders for every kind of run
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/adapters/runtime/paths.py`. The data folder is `LUMARA_DATA_DIR`, then `data` beside `Lumara.exe`, then `%LOCALAPPDATA%\Lumara`. A source run uses `data` in the repository.
  * Lumara refuses a data folder that is missing, write-protected, or inside the program's own files.
  * Added `tests/test_runtime_paths.py`, which uses real Windows permissions and a real folder link.
* **Public Interfaces / Targets Available:**
  * `RunContext.current()`, `resolve_paths(context) -> RuntimePaths`, `prepare_data_folders(paths)`, `DataMode`, `DataFolderError`
  * Milestone 5 must bundle `packaging/assets` under the name `assets`.

### Issue #14 — Checked application settings in settings.json
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/engine/settings.py` with the settings for one computer and their allowed values. The only setting so far is `log_level`.
  * Added `src/lumara/adapters/runtime/settings_file.py`. A damaged `settings.json` is renamed and reported, a save never leaves a half-written file, and entries from a newer version are kept.
  * Added `tests/test_settings.py` and `tests/test_settings_file.py`.
* **Public Interfaces / Targets Available:**
  * `AppSettings`, `LogLevel`, `LoadedSettings`, `SettingsProblem`, `SettingsError`, `parse_settings(values)`, `settings_values(settings)`
  * `SettingsStore` in `lumara.engine.ports.settings`, implemented by `JsonSettingsStore(path)`
  * A new setting needs a default in `AppSettings`, a line in `parse_settings` and `settings_values`, and a sample in `FIELD_SAMPLES`, or the tests fail.

### Issue #15 — Log lines without customer data
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/adapters/runtime/log_format.py`. It shows record IDs, whole numbers, enum members, and error types, and hides every other value. Errors are described by type, file name, line, and function, without their text.
  * Turned on the Ruff `G` rules, which refuse log messages built from values.
  * Added `check_log_messages` to `tests/shape_checks.py`. Log messages must be literal text, and a logger is created only with `LOG = logging.getLogger(__name__)`.
  * Added `tests/test_log_format.py`.
* **Public Interfaces / Targets Available:**
  * `SafeFormatter` and `safe_value(value)` in `lumara.adapters.runtime.log_format`
  * Use `%s` for every argument and `%d` only for whole numbers. Any other value with a number format gives `<arguments do not fit>`.

### Issue #16 — Log files of limited size, and unexpected errors
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/adapters/runtime/log_files.py`. Lumara's messages go to `lumara.log`, and five older files of at most 1 MB are kept. Messages from other libraries are left out.
  * No line is lost while another program has a log file open, or while several Lumara windows write to the same one. The file may then grow past 1 MB until the other program closes it.
  * An unexpected error in any thread is recorded by type and place. Ctrl+C and a normal exit are not.
  * Added `tests/test_log_files.py`. It runs real programs that end with an error, and holds real files open.
* **Public Interfaces / Targets Available:**
  * `start_logging(logs_dir, level)` and `stop_logging()` in `lumara.adapters.runtime.log_files`. The folder must exist, and `start_logging` raises `OSError` when the file cannot be opened.
  * A new `LogLevel` needs an entry in `PYTHON_LEVELS`, or a test fails.

### Issue #17 — Data folder, settings, and log connected at startup
* **Date:** 2026-12-31
* **Changes:**
  * `src/lumara/app.py` now prepares the data folder, loads the settings, and starts the log. `--version`, `--help`, and a wrong option still open no folder.
  * An unusable data folder, unreadable settings, or a log that cannot be opened gives a plain message and exit code 1. Damaged settings are reported, and Lumara still starts.
  * Added `tests/conftest.py`, which gives every test its own temporary data folder.
  * Added `tests/test_app_startup.py`. It starts a pretend installation in all four data modes and checks that the program's own files do not change.
* **Public Interfaces / Targets Available:**
  * `lumara.app.start_runtime(context) -> Runtime` with `paths` and `loaded`, `lumara.app.main(argv, context)`, `lumara.app.EXIT_FAILURE`
  * Call `stop_logging()` only after a normal finish, never in a `finally` block. Otherwise an unexpected error is not recorded.

### Issue #23 — Stored records, the storage port, and the clock
* **Date:** 2026-12-31
* **Changes:**
  * Added `src/lumara/engine/records.py`. `Stored` adds an ID, two UTC times, and a version to a plain business record.
  * Added the ports `Storage`, `ReadTransaction`, `WriteTransaction`, and `Clock`. No database implements `Storage` yet.
  * Added `tests/test_records.py`. It also runs Mypy on planted code and checks that a save inside a read is refused.
  * Added ADR-0001 with the reasons for this design.
* **Public Interfaces / Targets Available:**
  * `Stored`, `StorageError`, `RecordNotFoundError`, `StaleRecordError` in `lumara.engine.records`
  * `Storage.read()` and `Storage.write()`, with `get(kind, record_id)`, `add(value)`, and `save(record)`, in `lumara.engine.ports.storage`
  * `Clock` in `lumara.engine.ports.clock`, implemented by `SystemClock` in `lumara.adapters.runtime.system_clock` and by `FixedClock` in `tests/fakes.py`
  * To change a record, save `dataclasses.replace(record, value=new_value)`.

### Issue #24 — Safe connections to the SQLite database
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/adapters/database/connection.py`. It opens the database with settings that protect records from a crash, a second window, and a failed save.
  * Every database problem becomes a `StorageError` with a plain message that contains no saved value.
  * After a full disk or a similar error, SQLite undoes the whole transaction by itself. `Database` then refuses the rest of the block, so that it is never saved in part.
  * Added SQLAlchemy, the first library that ships with Lumara. Run the install command from `AGENTS.md` again after pulling this change.
  * Added `tests/test_database_connection.py`. It ends a real process by force, and starts several at the same moment.
* **Public Interfaces / Targets Available:**
  * `Database(path)` with `read()`, `write()`, and `close()` in `lumara.adapters.database.connection`. `read()` and `write()` give a SQLAlchemy `Connection` inside one transaction. The folder must exist.
  * Call `close()` at the end. Otherwise the file stays open, and Python reports a `ResourceWarning`.

### Issue #25 — Column types and the standard table layout
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/adapters/database/columns.py`. IDs are stored as text with hyphens, and times as UTC text that sorts in the order of the events.
  * A wrong value, or a time without a time zone, is refused before it is saved. Stored text in any other format is reported instead of guessed.
  * Added `src/lumara/adapters/database/tables.py` with the shared naming rule. It has no tables yet.
  * Added `tests/database_checks.py`, which reports each table that breaks the layout. `tests/test_database_guardrails.py` runs it on Lumara's tables.
* **Public Interfaces / Targets Available:**
  * `UuidText`, `UtcTimestamp`, and `record_table(name, metadata, *columns)` in `lumara.adapters.database.columns`
  * `METADATA`, `NAMING_RULE`, and `RECORD_TABLES` in `lumara.adapters.database.tables`
  * A new kind of record needs a table made with `record_table`, one column for each field with the same name, and an entry in `RECORD_TABLES`. A test fails when one of them is missing.

### Issue #26 — Upgrades for existing databases
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/adapters/database/upgrades.py`. Numbered upgrades bring an older database up to date, all together or not at all. There are none yet.
  * A database of another program, of a newer version, or with another history is refused and not changed.
  * `Database` has a second parameter, `Access`. `UPGRADE` leaves links unchecked while a table is replaced, and `LOOK` changes nothing in the file.
  * Added `tests/test_database_upgrades.py`. It upgrades made-up linked records, makes upgrades fail, and starts four real processes together.
  * Added ADR-0002 with the reasons for this design.
* **Public Interfaces / Targets Available:**
  * `upgrade_database(path, upgrades, clock) -> UpgradeResult`, `Upgrade(number, name, apply)`, and `UPGRADES` in `lumara.adapters.database.upgrades`
  * `Access.RECORDS` (default), `Access.UPGRADE`, and `Access.LOOK` in `lumara.adapters.database.connection`
  * `find_schema_differences(metadata, upgrades)` in `tests/database_checks.py`
  * To change a table, add an `Upgrade` at the end of `UPGRADES` and the same change in `tables.py`. A test fails when only one of them is done. Never change a released upgrade.

### Issue #27 — Saving and loading records
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/adapters/database/storage.py`, the first implementation of the `Storage` port.
  * Saving a version that someone else has already replaced raises `StaleRecordError`, and the first change stays.
  * Added `tests/contracts/test_storage_contract.py`. It uses only the `Storage` port, and runs on every database in `DATABASES` of `tests/storage_samples.py`.
  * Added `tests/test_database_storage.py`. Several threads save the same record at the same moment, and exactly one of them succeeds.
* **Public Interfaces / Targets Available:**
  * `SqlStorage(database, tables, clock)` with `read()`, `write()`, and `close()` in `lumara.adapters.database.storage`. The tables must already exist.
  * After a save, go on with the record that `save` returns. The old one counts as outdated, also in the same block.

### Issue #28 — Database opened at startup
* **Date:** 2027-01-01
* **Changes:**
  * `src/lumara/app.py` now creates or upgrades `lumara.db` in the data folder after the log has started. `--version`, `--help`, and a wrong option still open nothing.
  * A database that is damaged, busy, newer, or from another program gives a plain message and exit code 1, and is not changed. The log gets the type and place of the error, without the folder.
  * `UpgradeResult` also says whether the database was new.
  * Extended `tests/test_app_startup.py`. It starts several real processes together in a new data folder, and checks that records survive a restart in all four data modes.
* **Public Interfaces / Targets Available:**
  * `RuntimePaths.database_path`, `Runtime.storage`, and `lumara.app.stop_runtime(runtime)`
  * Call `stop_runtime` only after a normal finish, never in a `finally` block. It replaces the earlier direct call of `stop_logging`.
  * A new screen or service gets its records through `runtime.storage`.

### Issue #35 — Theme setting and colors
* **Date:** 2027-01-01
* **Changes:**
  * `src/lumara/engine/settings.py` has the setting `theme`, which is `light` (the default) or `dark`. An older `settings.json` still works, and gets the light theme.
  * Added `src/lumara/ui/palettes.py` with the colors of both themes. It does not import Tkinter.
  * Added `tests/test_palettes.py`, which measures the contrast of every color on its backgrounds.
* **Public Interfaces / Targets Available:**
  * `lumara.engine.settings.Theme`, `AppSettings.theme`
  * `lumara.ui.palettes`: `Palette`, `PALETTES`
  * Take every color from a `Palette`. Use `link` for blue text, because `accent` is too faint for text. A new color needs an entry in `CONTRAST_RULES`.

### Issue #36 — Background jobs
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/ui/worker.py`. Two background threads do slow work, and every handler runs on the window's thread. ADR-0003 has the reasons and measurements.
  * Each job ends with exactly one call of `on_done`, `on_error`, or `on_cancelled`. A failed job is in the log without its label.
  * Added `tests/test_worker.py`, which needs no window. One test starts a real program with a stuck job and checks that it ends.
* **Public Interfaces / Targets Available:**
  * `lumara.ui.worker`: `WorkerController(scheduler)` with `submit_job(label, work, handlers)`, `jobs`, `add_listener(callback)`, and `close()`, and also `Job`, `JobControl`, `JobHandlers`, `JobCancelled`, `Progress`, `Scheduler`
  * Work gets a `JobControl`. It calls `check_cancelled()` between two steps and `report(done, total)` for progress. It never touches a widget, and it writes files through a temporary file.

### Issue #37 — Theme on real windows
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/ui/theme.py`. `ThemeManager` changes the colors of all open and later widgets, and the title bars, at any time.
  * Added `src/lumara/ui/styles.py` with the colors and sizes of every `ttk` style and classic widget. Sizes follow the screen scale, and the height of list rows follows the font.
  * Added `src/lumara/adapters/runtime/display.py` for sharp text and dark title bars.
  * Added the `tk_root` fixture, `tests/window_pixels.py`, and `tests/color_checks.py`. `tests/test_theme.py` draws every widget in every state and compares pictures of both themes.
* **Public Interfaces / Targets Available:**
  * `lumara.ui.theme.ThemeManager(root, paint_title_bar)` with `apply(theme)` and `palette`
  * `lumara.ui.styles`: the style `Accent.TButton` for the main button of a screen, and `mix(color, other, share)`
  * `lumara.adapters.runtime.display`: `use_full_resolution()` before the first window, and `paint_title_bar(window_id, dark)`
  * New windows need no call. They get their colors and title bar by themselves.

### Issue #38 — Messages about errors
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/ui/errors.py`. An error in a click, a key press, or a timer is logged without private text, and the user gets a message. The window keeps working.
  * Messages open one after the other. An error that a timer repeats is shown once, and again only after ten seconds without it. The log gets every one.
  * Added `tests/test_errors.py`. `tests/hidden_desktop.py` keeps all test windows on a desktop that nobody sees.
* **Public Interfaces / Targets Available:**
  * `lumara.ui.errors.ErrorReporter(root, log_path)` with `install()` and `show_problem(title, message)`. The call returns at once, and the message opens a moment later.
  * `lumara.ui.errors.show_startup_problem(message)` for a problem before the main window exists. It waits for the user.
  * Let unexpected errors pass, and do not catch them in a screen. Use `show_problem` for a problem that the user can solve.

### Issue #39 — Records in tabs
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/ui/record_tabs.py`. The first tab shows the selected area, and each open record has its own tab, with its full title and a **Close** button on the page.
  * A page can refuse to close. `close_all` asks every page first, and closes either all of them or none.
  * Added `tests/test_record_tabs.py`. `tk_root` in `tests/conftest.py` now tries again when Windows refuses one of Tk's own files for a moment, which made one check of pull request 46 fail.
* **Public Interfaces / Targets Available:**
  * `lumara.ui.record_tabs.RecordTabs(parent)`, a `ttk.Frame` with `area_parent`, `show_area(title, page)`, `open_record(key, title, build)`, `rename(key, title)`, `close_record(key)`, and `close_all()`
  * `RecordKey(kind, record_id)`, and the protocol `RecordPage` with `widget` and `can_close()`
  * Build every area in `area_parent`. Build a record page in the widget that `build` receives, and start with the field that gets the keyboard focus.

### Issue #40 — Main window
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/ui/main_window.py`, `sidebar.py`, and `status_bar.py`. The window has all areas at the left, the tabs beside them, and the last message and the oldest job at the bottom.
  * Each area is built when it is first shown, and then kept. An area that cannot be built leaves the current one in place.
  * Closing asks the open records first. Then the window disappears, and the jobs are stopped.
  * Added `src/lumara/ui/window_styles.py` for the new styles, because `styles.py` is close to the size limit, and `src/lumara/ui/texts.py`, which shortens long names.
  * Tabs no longer run below the **Open records** button on Tk 8.6.12, which comes with Python 3.11.
  * Added `tests/test_main_window.py`, and the `set_scale` fixture in `tests/conftest.py`.
* **Public Interfaces / Targets Available:**
  * `lumara.ui.main_window.MainWindow(root, areas, worker)` with `show_area(key)`, `tabs`, `status`, and `close()`. Apply the theme before. The window opens by itself, with the first area.
  * `lumara.ui.sidebar.Area(key, title, build)`. List only areas that work.
  * `lumara.ui.status_bar`: `StatusBar.show(message, kind)` and `MessageKind` with `INFO`, `SUCCESS`, `WARNING`, and `ERROR`
  * `lumara.ui.texts.shorten(text, letters)`

### Issue #41 — Home and Settings
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/engine/settings_editor.py`. A new theme is saved without changing what another window or a text editor has changed in the meantime.
  * Added `src/lumara/ui/views/` with the areas Home and Settings. A theme is saved first and then applied at once. After a failed save, nothing changes, and the status bar says why.
  * `SettingsStore.load` sets a damaged `settings.json` aside, also while Lumara runs. `change_theme` therefore returns the problems that it found, and the status bar shows them.
  * Added the styles `Title.TLabel` and `Muted.TLabel`, and `MemorySettings` in `tests/fakes.py`.
  * Added `tests/test_settings_editor.py` and `tests/test_basic_views.py`.
* **Public Interfaces / Targets Available:**
  * `lumara.engine.settings_editor.SettingsEditor(store, settings)` with `settings` and `change_theme(theme)`, which returns `LoadedSettings`
  * `lumara.ui.views.home.HomeView(parent)`
  * `lumara.ui.views.settings.SettingsView(parent, editor, on_theme, status)`. Pass `ThemeManager.apply` as `on_theme`, and `MainWindow.status` as `status`.

### Issue #42 — Window at startup
* **Date:** 2027-01-01
* **Changes:**
  * `app.main` opens the main window with Home and Settings in the stored theme. After the window closes, the database and the log are closed too. This completes Milestone 4.
  * Every problem at startup is shown in a message box and on stderr, with exit code `1`. This includes errors that nobody expected. Stored settings that were not used are also named in the status bar.
  * `app.main` sets a shorter switch interval for Python. Without it, every call to Tk waited for a job that calculates, and Settings needed 246 milliseconds to open instead of 4.
  * Exit check of the milestone, in a real program: while a job calculates in Python, the longest pause of the window was 0.03 seconds, and the Cancel button stops the job. A job that ignores the cancel does not keep the program running.
  * Added `tests/test_app_window.py` and `tests/real_starts.py`. `tests/conftest.py` replaces the message box of Windows, and closes a forgotten window after 20 seconds.
  * A check on GitHub waited 15 minutes, because a failed test had left a window open and the next start waited for it. `app.main` now closes its window after an error too. pytest runs with `--capture=sys`, because Tk sometimes did not find its own files with the default, and ends a run after a test has worked for two minutes.
* **Public Interfaces / Targets Available:**
  * `lumara.app.main(argv, context, on_ready)`. `on_ready` gets the open `MainWindow` and may close it. An error in it ends the program.
  * `lumara.app.open_window(runtime)` returns the Tk window and the `MainWindow`. Add new areas to the list in `_fill_window`.
  * `tests/real_starts.py`: `close_window`, `run_script(data_dir, script)`, and `HIDDEN_START`
  * `python -m lumara` opens Lumara. Set `LUMARA_DATA_DIR` to a scratch folder first.

### Issue #51 — Smoke test
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/smoke.py` and the option `--headless-smoke`. It starts the real program once in each theme, with a temporary data folder and a transparent window, and then deletes the folder. The first failed check ends it with exit code `1`, and so does a hang of one minute.
  * `--smoke-report FILE` also writes the result to a file, because the finished `.exe` has no console. Every option works without one.
  * During a smoke test, an error in a click or a timer goes to the report. Otherwise, it would open a message that nobody can close.
  * Added `packaging/assets/` for the read-only files that ship with Lumara. The smoke test fails if the folder is empty or missing.
  * Added `tests/test_smoke.py`.
* **Public Interfaces / Targets Available:**
  * `python -m lumara --headless-smoke [--smoke-report FILE]`, with exit code `0` or `1`
  * `lumara.smoke.run_smoke(prepare, report_path)`. `smoke.py` must not import adapters. `app.py` hands it a `SmokeTarget`.
  * `lumara.app.open_window(runtime, on_error)`. With `on_error`, nobody sees the window, and the function receives its errors.
  * `MainWindow.area_keys` and `MainWindow.worker`. The smoke test opens a new area by itself.
  * `app.py` is close to the limit of 350 lines. Move a part into a file of its own before adding more.

### Issue #52 — Icon
* **Date:** 2027-01-01
* **Changes:**
  * Added the logo as `packaging/logo.png`. `packaging/make_icon.py` cuts out its symbol, makes the background transparent, and writes `packaging/assets/lumara.ico` with ten sizes. It replaces the plain letter that the issue had planned.
  * Every window has the icon, in the exact sizes that Windows asks for at the scale of the screen. Without a usable file, Lumara writes a warning to the log and starts normally.
  * The taskbar no longer groups a run from source with Python.
  * The smoke test also fails for a warning in the log, because a build without the icon would otherwise pass.
  * Moved the command-line options from `app.py` to `src/lumara/command_line.py`.
  * Added `tests/test_icon.py` and `tests/window_icons.py`.
* **Public Interfaces / Targets Available:**
  * `.venv\Scripts\python.exe packaging/make_icon.py`. Run it after a change of the logo, and commit both files.
  * `lumara.adapters.runtime.display`: `show_icon(window_id, path)` and `name_program()`
  * `lumara.command_line.read_options(arguments)`, which returns `Options`
  * `tests/real_starts.py`: `ICON`. A test that pretends an installation needs a copy of it in `assets`.

### Issue #53 — Lumara.exe
* **Date:** 2027-01-01
* **Changes:**
  * Added PyInstaller to the `dev` tools, and `packaging/lumara.spec`, which builds `dist/Lumara.exe`: one file without a console, with the icon, the assets, and the version details for Windows. The version comes from `lumara.__version__`.
  * Added `scripts/smoke-exe.ps1`. It waits for the program, prints the report, and passes on the exit code. A missing file, a missing report, and a hang of two minutes give exit code `1`.
  * Added `tests/test_packaging.py`, which needs no build.
  * The tests of the smoke test no longer leave folders behind in the temporary folder of Windows.
* **Measurements** (Windows 11, Python 3.14.7, a fast desktop computer):

  | | `Lumara.exe` | Without TLS, XML, compression, and three database dialects |
  |---|---|---|
  | Size | 18.5 MB | 16.6 MB |
  | First start until the window is visible | 2.0 s | 1.7 s |
  | Later starts | 1.8 to 1.9 s | 1.6 to 1.7 s |

  * Windows had read the files shortly before. The first start after the computer was switched on can take longer, and was not measured.
  * Nothing is left out. It would save 0.2 seconds, and email and PDF files will need some of these parts.
* **Public Interfaces / Targets Available:**
  * Build: `.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec`, which takes half a minute
  * Test: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/smoke-exe.ps1 [-Program FILE] [-TimeoutSeconds N]`

### Issue #54 — Lumara.exe like an office user
* **Date:** 2027-01-01
* **Changes:**
  * Added `tests/exe_checks.py`, with nine checks. Each one starts the real `dist/Lumara.exe` on a hidden desktop, and closes it with the X of its window. It covers a normal start, a portable `data` folder, a write-protected program folder, a replaced and a moved program, two windows, the cleanup after closing, and a damaged database. All of it works, so nothing in Lumara had to change.
  * The checks prove that `where.exe` finds `cmd` but no Python, and that no file of the Python on the computer is loaded.
  * They are not part of the normal test run. Without a build, they fail. `tests/test_packaging.py` checks this.
* **Measurement:** A closed Lumara ends after 0.4 seconds, and its 27 MB of temporary files are gone.
* **Public Interfaces / Targets Available:**
  * Check: `.venv\Scripts\python.exe -m pytest tests/exe_checks.py -v` after a build, which takes half a minute
  * `tests/running_exe.py`: `RunningExe(program, environment)`, `Window`, `loaded_files(process_id)`, and `wait_until(condition, what)`
  * `tests/hidden_desktop.py`: `DESKTOP_NAME`

### Issue #55 — Lumara.exe on GitHub
* **Date:** 2027-01-01
* **Changes:**
  * Added the job `standalone-exe` to `.github/workflows/ci.yml`. It builds `Lumara.exe`, runs `tests/exe_checks.py`, and offers the file for download for 14 days as `Lumara-<version>-<commit>`.
  * Added the job `exe-without-python`. A second computer, which has only this file and the scripts, runs the smoke test while no Python can be found.
  * Added the option `-HidePython` to `scripts/smoke-exe.ps1`. The program then gets only `System32` as its `PATH`, and no variable that begins with `PYTHON`. The script fails if `where.exe` still finds a Python, and also if it does not find `cmd`, because the search then proves nothing.
  * `tests/test_ci_workflow.py` also reports a missing build, check, upload, or smoke test, an upload before the check, Python on the second computer, a condition that can skip a step, and a job without a time limit.
  * This completes Milestone 5 (Standalone `.exe`), and Phase 1 (Foundation).
* **Exit check of the milestone**, on GitHub with temporary branches:

  | Version | Build and check | Smoke test without Python |
  |---|---|---|
  | Real | passed | passed |
  | The smoke test starts `python`, which GitHub has | passed | **failed**, with the report in the log |
  | The `.exe` without its data files | **failed**, and no file was offered | did not start |

* **Measurement:** The whole run takes 3 minutes and 11 seconds. The two new jobs end after 2 minutes, beside the tests, which take the longest. The download has 19 MB.
* **Public Interfaces / Targets Available:**
  * `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/smoke-exe.ps1 -HidePython`
  * Download: see "Download the Newest Build" in `README.md`

### Issue #61 — Finding records by a field
* **Date:** 2027-01-01
* **Changes:**
  * Added `find` to the `Storage` port and to `SqlStorage`. It returns every record with exactly the given values, always in the order of the first save.
  * A field that does not exist, or a value of another type, raises `TypeError`. SQLite would otherwise find nothing, or convert the value: a search for the text "12" would find the number 12.
  * Added two column types to `src/lumara/adapters/database/columns.py`, for a choice such as a role and for yes/no.
  * The made-up people in `tests/storage_samples.py` have a choice and a yes/no field, so the storage contract covers both.
* **Public Interfaces / Targets Available:**
  * `ReadTransaction.find(kind, **fields) -> list[Stored]`, such as `find(User, username="jane")`. None finds an empty optional field. It also works in a write transaction. It is for short lists only.
  * `ChoiceText(choices)` and `YesNo` in `lumara.adapters.database.columns`. Each value of the enum must be text.

### Issue #62 — User accounts
* **Date:** 2027-01-01
* **Changes:**
  * Added `src/lumara/engine/models/users.py` with the first business record of Lumara, and the rules for usernames and full names.
  * Added `src/lumara/engine/input_errors.py`. An `InputError` names the field of a form, and never repeats what was typed.
  * Added the table `users` and the first upgrade, "add users". A database from an earlier Lumara gets the table at the next start.
  * A username has one spelling: "Jane", "JANE", and "jane" are the same user. The database refuses a second one, and `User` refuses another spelling.
  * `tests/test_database_upgrades.py` pins the name and the result of each released upgrade in `RELEASED`, so that nobody changes one by accident.
  * The tests no longer expect a fixed number of upgrades. `use_samples` in `tests/test_app_startup.py` adds its tables after the real ones.
* **Public Interfaces / Targets Available:**
  * `User`, `Role`, `check_username(text)`, and `check_full_name(text)` in `lumara.engine.models.users`
  * `InputError(field, message)` in `lumara.engine.input_errors`
  * `view.find(User, username=check_username(text))` finds a user. Use `check_username` for saving and for searching.
  * A new upgrade also needs an entry in `RELEASED`.

### Issue #63 — Passwords and the sign-in service
* **Date:** 2027-01-02
* **Changes:**
  * Added `src/lumara/engine/passwords.py`. It stores passwords with `scrypt`, and refuses new ones that are easy to guess.
  * Added `src/lumara/engine/sign_in.py`. It creates the first administrator, signs people in, confirms a password for the lock, and changes the own password. No window uses it yet.
  * Five wrong passwords in a row for one username start a pause of 30 seconds. An unknown username behaves like a known one.
  * Added ADR-0004 with the reasons and the limits.
  * Added `open_lumara(path, clock)` to `tests/storage_samples.py`. It opens a database with Lumara's own tables.
  * Corrected the smoke test, which opens two windows after each other. It now cleans up the first one itself. Before, a background job could do this, and that sometimes ended the program with Tk 8.6.
  * Two tests of the smoke test no longer expect that both areas open within half a second, which failed on a busy computer.
* **Public Interfaces / Targets Available:**
  * `PasswordHasher(cost)` with `hash`, `verify`, `needs_update`, and `decoy`, and `check_new_password(password, username)` in `lumara.engine.passwords`. Tests use the cost 2.
  * `SignInService(storage, hasher, clock)` with `needs_setup`, `create_first_administrator`, `sign_in`, `confirm_password`, and `change_own_password` in `lumara.engine.sign_in`. Call them in a background job.
  * `SignedInUser` is what windows get. `SignInError` is for the user to read. `SignInPausedError.remaining` is the time until the next try, and `AlreadySetUpError` means that another window was faster.
  * In `change_own_password`, an `InputError` is about the new password, and a `SignInError` about the current one.

### Issue #64 — Permissions and the service for users
* **Date:** 2027-01-02
* **Changes:**
  * Added `src/lumara/engine/permissions.py`. It decides which role may do what, and looks at the newest role of a person instead of the one at the sign-in.
  * Added `src/lumara/engine/users.py`. Administrators can list, add, and change users, turn accounts off and on, and set a temporary password. No window uses it yet.
  * Nobody can change their own role or turn off their own account. At least one active administrator is therefore always left, also when two of them change each other at the same moment.
  * The `Storage` port now promises that everything a `write()` block has read is still true when it saves. SQLite did this already, and the contract tests check it for every later database.
  * Moved the made-up users and `SlowHasher` from `tests/test_sign_in.py` to `tests/user_samples.py`.
* **Public Interfaces / Targets Available:**
  * `Permission`, `allows(role, permission)`, `load_user_with(transaction, user_id, permission)`, and `PermissionDeniedError` in `lumara.engine.permissions`. Add each new permission to `ALLOWED_ROLES`, and to `DECISIONS` in `tests/test_permissions.py`.
  * `UserService(storage, hasher)` with `list_users`, `add_user`, `change_user`, `set_active`, and `reset_password`, and `UserSummary` in `lumara.engine.users`. The first argument of each method is the ID of the person who is signed in. Call `add_user` and `reset_password` in a background job.
  * Each change returns the new `UserSummary`. Keep it for the next change, because an older `row_version` raises `StaleRecordError`.

### Issue #65 — Windows for the first start, the sign-in, and a new password
* **Date:** 2027-01-02
* **Changes:**
  * Added `src/lumara/ui/sign_in_window.py` with the pages **Set up Lumara**, **Sign in**, and **Choose a new password**. Lumara does not open it yet, which is issue #66.
  * Added `src/lumara/ui/widgets/fields.py` with a text field and a form. Every problem is shown below its field, and Enter does the same as the button.
  * Passwords are checked in the background, so the window can be moved and closed meanwhile. After too many wrong passwords, the window counts the seconds, and the button works again by itself.
  * Each page starts with hidden passwords. Copying from a hidden field gives only dots.
  * Added `tests/form_robot.py`. It types, presses keys, clicks, and reads in a window like a person.
* **Public Interfaces / Targets Available:**
  * `SignInWindow(root, service, worker)` in `lumara.ui.sign_in_window`. Apply the theme first. `user` is the `SignedInUser` after the window has closed, or None. `close()` does the same as the X. The constructor raises a `StorageError` if the users cannot be read.
  * `TextField(parent, label, hidden)` and `Form(parent, plans, button, on_send)` with `FieldPlan(key, label, hidden)` in `lumara.ui.widgets.fields`. The key is the field that an `InputError` names, so `show_field_problem(error)` finds its place. Call `wait` before a background job and `go_on` after it.
  * A form with the keys `password` and `REPEATED` sends nothing while both texts are different.
  * In a background job, catch errors that the user can correct, and return them. The worker writes every other error to the log as a mistake in Lumara.
