# ADR-0003: Background Jobs on Two Daemon Threads

* **Status:** Accepted
* **Date:** 2027-01-01
* **Related Tasks / PRs:** `#36`, used by `#40` and `#42`

## Context
Lumara reads inboxes, builds PDFs, and indexes documents, which can take minutes. Tkinter has one thread, and a window whose thread is busy does not react at all. Tests on Windows with Python 3.14 showed what can go wrong:

* `ThreadPoolExecutor` kept the program running after its window had closed, until the last job ended. With a stuck network connection, that could be forever.
* Python runs the code of only one thread at a time. While jobs calculated in pure Python, the longest pause of a window was 0.1 seconds with one job, 0.2 with two, 0.35 with three, and 0.4 to 0.6 with four. A shorter `sys.setswitchinterval` did not help.
* When a background thread cleaned up a variable of a window that was already closed, Tkinter reported an error, because it may only be used on its own thread.

## Decision
* **Two daemon threads** in `src/lumara/ui/worker.py` take jobs from a queue, in the order they were added. Python ends such threads together with the program.
* **The window asks for news.** While a job is unfinished, `after` looks for endings and progress every 50 milliseconds. Handlers run there and never reach a background thread.
* **A cancel is a request.** The work calls `check_cancelled()` between two steps. A job that still waits never starts.
* **The answer says what really happened.** Work that finished before it noticed the cancel is reported as done, because its change was made.
* **Closing waits at most one second** for all jobs together, and then leaves the rest behind.

## Alternatives Considered
* **`ThreadPoolExecutor`:** See above. Its threads cannot be made daemon threads.
* **Separate processes:** They never slow the window down, and they can be stopped at any time. Each would start another copy of the `.exe`, could not share the open database, and could send only simple data. They stay an option for one heavy job.
* **`asyncio`:** The database, PDF, and mail libraries block, so they would need threads anyway.
* **Stopping a thread by force:** Python has no safe way to do it.

## Consequences
* **Positive:** The window stays usable, always closes, and shows every result on the right thread. Tests need no window.
* **Trade-offs / Risks:** A job can end in the middle when Lumara closes. The database undoes an unfinished transaction. Work that writes a file must write a temporary file and rename it. Two jobs that wait for the network keep a third one waiting, so network code needs time limits.
* **Guardrails:** `tests/test_worker.py` starts a real program with a stuck job and checks that it ends. Another test fails when the number of threads changes, so that the pauses are measured again first.
