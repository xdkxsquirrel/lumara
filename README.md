# Lumara

> **A standalone Windows desktop CRM and document management workspace for client-service teams — zero Python installation required.**

[![Target Platform](https://img.shields.io/badge/Platform-Windows%20Standalone%20.exe-0078D6?style=flat-square)](#standalone-windows-executable-pyinstaller)
[![GUI](https://img.shields.io/badge/GUI-Python%20Tkinter%20%2F%20ttk-3776AB?style=flat-square)](#desktop-workspace-screens--user-experience)
[![Packaging](https://img.shields.io/badge/Packaging-PyInstaller%20One--File-FF9900?style=flat-square)](#standalone-windows-executable-pyinstaller)
[![Storage](https://img.shields.io/badge/Database-Local%20SQLite%20Now%2C%20Remote%20Later-003B57?style=flat-square)](#local-database-today-remote-database-later)
[![Code Quality](https://img.shields.io/badge/Quality-Ruff%20%2B%20Mypy%20%2B%20AST%20Guardrails-2ECC71?style=flat-square)](#pythonic-clean-code--engineering-standards)

**Lumara** keeps a team's customers, work, documents, questionnaires, and follow-ups in one native desktop application built with **Python**, **Tkinter (`ttk`)**, and **SQLite**, distributed as a single self-contained **PyInstaller Windows `.exe`**.

It answers three questions for every customer:
1. **Who owns the work?** Every open case has one owner, a stage, and a next action date.
2. **What is missing?** Document requests and questionnaires show what has been asked for, received, or waived.
3. **What happens next?** Calls, reminders, and customer updates are scheduled from the same record and logged on one timeline.

Lumara works for any business that serves customers case by case. Tax offices are the expected first users, so a **Tax Practice pack** supplies their stages, document types, and forms without building tax rules into the core.

> **Important Philosophy:** Lumara **never lets work go quiet, and never claims more than it knows.** An open case cannot be saved without a next action date. A message is marked `Accepted` when the mail or SMS provider takes it, because that is not proof the customer received it.

> **Project status:** Early development. This README describes the product being built. Lumara starts as a [finished program](#download-the-newest-build) with an empty window and a local database, and no product features exist yet. See the [Implementation Roadmap](#implementation-roadmap) and [`MILESTONES.md`](MILESTONES.md).

---

## Table of Contents

1. [Why Lumara?](#why-lumara)
2. [From Tax Software to General CRM](#from-tax-software-to-general-crm)
3. [Customer Lifecycle & Working Rules](#customer-lifecycle--working-rules)
4. [Desktop Workspace Screens & User Experience](#desktop-workspace-screens--user-experience)
5. [Document Management](#document-management)
6. [Questionnaires & Fillable PDFs](#questionnaires--fillable-pdfs)
7. [Messages, Reminders & Automation](#messages-reminders--automation)
8. [Industry Packs](#industry-packs)
9. [System Architecture & Boundary Isolation](#system-architecture--boundary-isolation)
10. [Non-Blocking Desktop Concurrency & Scheduled Jobs](#non-blocking-desktop-concurrency--scheduled-jobs)
11. [Local Database Today, Remote Database Later](#local-database-today-remote-database-later)
12. [Security & Privacy](#security--privacy)
13. [Standalone Windows Executable (PyInstaller)](#standalone-windows-executable-pyinstaller)
14. [Pythonic Clean Code & Engineering Standards](#pythonic-clean-code--engineering-standards)
15. [Autonomous GitHub Development Workflow](#autonomous-github-development-workflow)
16. [Implementation Roadmap](#implementation-roadmap)
17. [Developer Setup, Configuration & Limits](#developer-setup-configuration--limits)

---

## Why Lumara?

| Capability | Lumara Desktop App |
|---|---|
| **Distribution** | Single standalone Windows `.exe` built with **PyInstaller**. Double-click to run, with **zero Python installation**, no web server, and no Docker, Redis, or PostgreSQL to set up. |
| **One Customer Record** | People and companies, their relationships, cases, documents, questionnaires, calls, messages, and payments on a single timeline. |
| **Document Management** | Encrypted file vault with types, tags, versions, previews, text search, document requests, and retention rules. |
| **Questionnaires Built In** | Design a form, email it as a fillable PDF, import the reply, review the answers, and file a final PDF ready for signature. |
| **Fits Your Industry** | Stages, document types, custom fields, and templates come from installable **industry packs**. The core program has no tax-specific rules. |
| **Your Data, Your Location** | Local SQLite database first. A planned remote database lets a whole team share the same records from different PCs. |
| **Honest Records** | Field-level change history, and message states that separate "sent to the provider" from "unknown" and "failed". |
| **Clean Codebase** | Pure Python engine separated from Tkinter, storage, and network code, with small functions (<= 35 lines), strict `mypy` typing, `ruff` linting, and automated AST guardrails. |

---

## From Tax Software to General CRM

Lumara replaces two earlier programs: the original **Lumara**, a Django web application for tax preparation teams, and the **Client Questionnaire Workflow Studio**, a Tkinter prototype for fillable PDF forms. Their working behavior carries over under general names.

| Earlier Program | New Lumara | What Changes |
|---|---|---|
| Client | **Customer** | A person or a company, with relationships such as spouse, employee, or owner. |
| Tax return | **Engagement** | Any recurring or one-time piece of work with a period, status, and custom result fields. |
| Ticket | **Case** | Same owner, priority, tasks, next action, and timeline. Works with or without an engagement. |
| Five fixed tax statuses | **Pipeline** | Editable stages per type of work. |
| Assigned preparer | **Owner** | Any staff member. |
| Document checklist | **Document request** | Same Needed / Received / Waived states, now linked to the actual file. |
| Client fee | **Payment** | Recorded payments first, then invoices. |
| Calls, templates, surveys, reports | **Calendar, Messages, Reports** | Same rules without the web server. Surveys go out as short questionnaires. |
| Questionnaire Studio's four tabs | **Questionnaires screen** | Builder, send, import, and history now work from a customer record instead of typed-in names. |
| PostgreSQL, Redis, Celery, Gunicorn | **SQLite and an in-app job runner** | One process on one PC, until the remote database milestones. |

---

## Customer Lifecycle & Working Rules

Every customer follows the same path, whatever the industry. Stage names and timings are defaults that a pipeline or industry pack can change.

```mermaid
flowchart TD
    NEW["New Customer: Typed In or Imported"] --> ONB["Onboarding Case Opened - Next Action Due Tomorrow"]
    ONB --> OWNER{"Owner Chosen?"}
    OWNER -->|"Yes"| WORK["OPEN - Tasks, Calls & Notes"]
    OWNER -->|"No"| AUTO["Assign to Active Staff Member With Fewest Open Cases"]
    AUTO --> WORK

    WORK --> MISSING{"Documents or Answers Missing?"}
    MISSING -->|"Yes"| WAIT["WAITING ON CUSTOMER - Document Requests & Questionnaires"]
    MISSING -->|"No"| REVIEW["IN REVIEW - Staff Check the Work"]

    WAIT --> REPLY{"Customer Replied?"}
    REPLY -->|"No Activity for 5 Days"| REMIND["Remind Customer & Alert Owner"]
    REMIND --> WAIT
    REPLY -->|"Everything Received or Waived"| REVIEW

    REVIEW -->|"Something Is Missing"| WAIT
    REVIEW -->|"Approved"| READY["READY TO COMPLETE"]
    READY --> CLOSED["CLOSED - Record Time, Cancel Upcoming Calls, Send Confirmation & Survey"]
    CLOSED -->|"Reopened"| WORK

    style WORK fill:#1e2d4a,stroke:#7aa2f7,color:#7aa2f7
    style WAIT fill:#4a3b1d,stroke:#e0af68,color:#e0af68
    style REMIND fill:#4a3b1d,stroke:#e0af68,color:#e0af68
    style REVIEW fill:#35264a,stroke:#bb9af7,color:#bb9af7
    style READY fill:#1d3d2a,stroke:#9ece6a,color:#9ece6a
    style CLOSED fill:#2a2e3a,stroke:#a9b1d6,color:#a9b1d6
```

### Enforced Rules & Default Timings

| Rule / Check | Enforcement | Core Specification |
|---|---|---|
| **Next Action Required** | **Binding** | An open case cannot be saved without a next action date. |
| **Every Case Has an Owner** | **Binding** | If no owner is chosen, Lumara assigns the active staff member with the fewest open cases, or the person creating the case when there is no other staff. |
| **Contact Preference** | **Binding** | Email, SMS, or phone. Lumara uses only the preferred channel and never falls back to another. A phone preference always becomes a manual follow-up. |
| **No Uncertain Repeats** | **Binding** | If a send is interrupted, the message becomes `Unknown` and waits for a person to check the provider. Lumara does not send it again by itself. |
| **Visible Records Only** | **Binding** | Staff see customers and cases assigned to them. Administrators see everything. |
| **Closing & Reopening** | **Binding** | Closing records the time and cancels unfinished future calls. Reopening removes the case from closed totals until it closes again. |
| **Response Deadline** | Default | 24 hours after a case opens. An overdue case alerts its owner once per deadline. |
| **Aging** | Default | A case with no activity for 48 hours is flagged as aging. |
| **Customer Update Calls** | Default | Every 7 days per customer, scheduled 60 days ahead while a case is open. |
| **Document Reminder** | Default | After 5 days without activity in a waiting stage. |
| **Satisfaction Score** | Default | 1 to 5, requested once after a case closes. |

---

## Desktop Workspace Screens & User Experience

Lumara replaces a browser interface with a **native Tkinter (`ttk`) desktop window**: a sidebar for the main areas, a search box that is always available, and customer records that open in tabs. The default light theme keeps the original Lumara colors (`#f5f7fa` canvas, `#0d6efd` accent), and a dark theme is included.

```mermaid
flowchart LR
    APP["Lumara Desktop Window"] --> S1["Home"]
    APP --> S2["Customers"]
    APP --> S3["Cases"]
    APP --> S4["Calendar"]
    APP --> S5["Documents"]
    APP --> S6["Questionnaires"]
    APP --> S7["Messages"]
    APP --> S8["Reports"]
    APP --> S9["Settings"]

    S1 --> H1["My Queue: Due, Overdue & Aging Cases"]
    S1 --> H2["Administrator View: Workload & Team Totals"]

    S2 --> C1["List, Filters & Saved Views"]
    S2 --> C2["Customer Record"]
    C2 --> C3["Timeline, Details & Relationships"]
    C2 --> C4["Cases, Engagements, Documents & Payments"]

    S3 --> K1["Queue Table"]
    S3 --> K2["Kanban Board by Stage"]
    S3 --> K3["Case Detail: Tasks, Next Action, Timeline & History"]

    S4 --> D1["Month View & Next 14 Days"]
    S5 --> E1["Library, Search & Preview"]
    S5 --> E2["Open Document Requests"]
    S6 --> Q1["Builder, Send, Review Replies & History"]
    S7 --> M1["Templates & Delivery Log"]
    S8 --> R1["Charts, Staff Workload & CSV Export"]
    S9 --> G1["Users, Pipelines, Custom Fields, Packs, Email, SMS & Backups"]
```

### Highlighted Desktop Features

* **Customer Timeline:** Calls, emails, SMS, meetings, internal notes, automatic messages, documents, and stage changes in one dated list, filtered by type or case.
* **Case Queue and Kanban Board:** Two views of the same work. Drag a card to change its stage, or use the keyboard and menu. Both apply the same rules.
* **Calendar:** A month view and a 14-day list of customer calls, with regular update calls created from each customer's preferred frequency.
* **Global Search:** Finds customers, companies, cases, notes, and documents from one box. Results respect what the signed-in user may see.
* **Document Drop:** Drag files from Windows Explorer onto a customer, case, or open document request.
* **Administrator Dashboard:** Open, overdue, and aging cases, cases closed this month, staff workload, and average satisfaction.
* **Dry-Run Mode:** A visible switch that writes outgoing email and SMS to a local folder instead of sending them, for training and testing.

---

## Document Management

Documents belong to a customer, and can also be linked to a case, an engagement, or a request.

* **File Vault:** Lumara copies each file into its own managed folder, stores it encrypted, and records a SHA-256 fingerprint to detect damage and duplicates. The original file stays where it was.
* **Types, Tags & Folders:** Document types come from the installed industry pack and can be edited. Filters combine type, tag, customer, period, and date.
* **Versions:** Replacing a file adds a version. Earlier versions stay available with the date and the person who made the change.
* **Document Requests:** A checklist of what the customer still owes, marked **Needed**, **Received**, or **Waived**. Dropping a file on a request marks it received and links the file.
* **Preview & Text Search:** View PDFs and images inside Lumara, and search the text of PDF, Word, and plain-text files. Scanned images without text are not searchable. Documents marked sensitive are never added to the search index.
* **Retention & Recycle Bin:** Deleted files can be restored until their retention period ends. A legal hold blocks deletion. Permanent deletions are logged.

---

## Questionnaires & Fillable PDFs

This area brings in everything the Client Questionnaire Workflow Studio does, connected to customer records.

```mermaid
flowchart LR
    BUILD["Build Template"] --> SEND["Create Fillable PDF with Reference ID"]
    SEND --> MAIL["Email to Customer"]
    MAIL --> BACK{"How Does It Return?"}
    BACK -->|"Inbox Check (IMAP)"| READ["Read Answers from PDF"]
    BACK -->|"Drag & Drop or File Picker"| READ
    BACK -->|"Paper or Phone"| TYPE["Type Answers In"]
    READ --> CHECK["Review: Missing Required Answers Highlighted"]
    TYPE --> CHECK
    CHECK --> FINAL["Final Read-Only PDF with Signature & Date Lines"]
    CHECK --> UPDATE["Approve Updates to the Customer Record"]
    FINAL --> VAULT["Filed in the Document Vault"]
```

| Step | Specification |
|---|---|
| **Template Builder** | Five question types: single-line text, multi-line text, checkbox, dropdown, and date. Add, edit, reorder, duplicate, and delete questions, with required flags, help text, and editable agreement and closing text. |
| **Fillable PDF** | Standard AcroForm fields named after each question, with a unique Reference ID such as `REF-20261226-A3F9` in the document. Works in common PDF readers. |
| **Email** | Subject and body placeholders such as `{client_name}`, `{document_title}`, and `{reference_id}`, with a preview before sending. |
| **Import** | Matches a reply to its customer by Reference ID. If a PDF has lost its form fields, Lumara says so and offers manual entry. |
| **Review** | Edit any answer before accepting it. Changing a customer record from an answer always needs approval. |
| **Final PDF** | A read-only summary with the agreement text, answers, and signature and date lines for both parties. Electronic signing is a later milestone. |
| **Tracking** | `Sent`, `Responses Imported`, and `Final PDF Generated`, visible in the questionnaire history and on the customer's timeline. |

Existing JSON templates from the Studio can be imported.

---

## Messages, Reminders & Automation

| Event | What Lumara Does |
|---|---|
| **Stage change** | Queues a customer update. Closing a case queues a confirmation and, if none was sent before, a satisfaction survey. |
| **Weekly review** | Sends updates for cases in waiting or review stages. |
| **Five days waiting without activity** | Queues a document reminder to the customer and alerts the case owner. |
| **Overdue case** | Queues one alert per case, deadline, and owner, including deadlines missed while Lumara was closed. |
| **Next actions due** | Groups today's and overdue actions into one daily email per staff member. |
| **Custom rules** | Administrators combine a trigger, conditions, and actions. For example: when a case enters *Waiting on Customer*, create a document request. |

Each message moves through visible states. Lumara checks the customer's preference and the case again immediately before sending, so an outdated message is skipped.

```mermaid
stateDiagram-v2
    state "Pending" as pending
    state "Sending" as sending
    state "Accepted" as accepted
    state "Failed" as failed
    state "Skipped" as skipped
    state "Unknown" as unknown

    [*] --> pending : Message queued with a unique key
    [*] --> skipped : Phone preference or no usable address
    pending --> sending : Job runner claims the message
    sending --> accepted : Provider takes the message
    sending --> pending : Error, retry after 1, 2, then 4 minutes
    sending --> failed : Not configured, or 4 attempts used
    sending --> skipped : Preference, address, or case changed
    sending --> unknown : Interrupted for over 10 minutes
    failed --> pending : Staff fix the cause and retry
    unknown --> [*] : Staff check with the provider
    accepted --> [*]
    skipped --> [*]
```

Message templates use a fixed list of merge tags, such as `{{ customer.first_name }}` and `{{ case.stage }}`. Unknown tags stay visible as typed, and template text is never executed.

---

## Industry Packs

An industry pack is a versioned file of settings. It adds names and templates, never program code.

| A Pack Can Supply | General Pack (Default) | Tax Practice Pack |
|---|---|---|
| **Pipeline stages** | Open, Waiting on Customer, In Review, Ready to Complete, Closed | Open, Awaiting Client Docs, Preparer Review, Ready for Filing, Filed / Closed |
| **Engagement type** | Project | Tax Return, one per customer and tax year |
| **Custom fields** | None | Federal refund, state refund, filing date |
| **Document types** | Contract, Identification, Correspondence, Other | W-2, 1099, 1098, Prior-Year Return, Driver's License / ID, Social Security Card, Other |
| **Templates** | Onboarding questionnaire and general messages | Tax intake questionnaire, missing-document and filing messages |

Installing a pack shows what it will add. Updating a pack never overwrites something you changed. A boundary check in every build fails if tax terms appear in the engine code.

---

## System Architecture & Boundary Isolation

Lumara keeps its rules in a pure Python **engine**. Tkinter screens sit on one side, and storage, mail, SMS, and PDF **adapters** sit on the other. The engine defines the interfaces it needs (**ports**), so the local database can be replaced by a remote one without rewriting the rules or the screens.

```mermaid
flowchart TB
    subgraph ENTRY["src/lumara/app.py (Composition Root)"]
        PATHS["Frozen / Source Path Resolver"]
        WIRE["Chooses Adapters & Starts the App"]
        CLI["--headless-smoke Entrypoint"]
    end

    subgraph UI_LAYER["src/lumara/ui/ (Thin Tkinter Presentation Layer)"]
        SHELL["Main Window, Sidebar & Search"]
        VIEWS["Customer, Case, Document & Questionnaire Views"]
        WORKER["WorkerController (Threads + Queue + root.after)"]
    end

    subgraph ENGINE["src/lumara/engine/ (Pure Python Domain Core - ZERO GUI, SQL, or Network Imports)"]
        SERV["Services: Customers, Cases, Documents, Questionnaires, Messages, Reports"]
        RULES["Rules: Pipelines, Deadlines, Permissions, Automation, Packs"]
        PORTS["Ports: Storage, FileStore, MailSender, MailReader, SmsSender, PdfForms, SecretStore, Clock"]
    end

    subgraph ADAPTERS["src/lumara/adapters/ (Replaceable Connections)"]
        DBA["Database (SQLite Now, PostgreSQL Later)"]
        FILES["File Vault (Local Now, Remote Later)"]
        MAILA["SMTP, IMAP, Twilio & Dry-Run"]
        PDFA["Fillable PDF Writer, Reader & Final PDF"]
        SECRET["Windows Credential Manager"]
    end

    ENTRY --> UI_LAYER
    ENTRY --> ADAPTERS
    UI_LAYER -->|"Typed Requests & Frozen Dataclasses"| SERV
    SERV --> RULES
    SERV --> PORTS
    ADAPTERS -.->|"Implement"| PORTS
```

### Target Repository Structure

```text
lumara/
├── AGENTS.md                         # Autonomous task protocol & engineering rules
├── CLAUDE.md                         # Claude Code directive (@AGENTS.md)
├── MILESTONES.md                     # Ordered milestones / epics with exit checks
├── PROGRESS.md                       # Append-only architectural & interface log
├── README.md                         # Product specification & architecture blueprint
├── pyproject.toml                    # Dependencies, Ruff, Mypy & Pytest configuration
├── .agents/skills/                   # Planner, worker, review & memory runbooks
├── .ai/boundary-rules.json           # Forbidden imports & terms per layer
├── .github/                          # Issue forms, PR template & CI
├── docs/
│   ├── adr/                          # Architecture Decision Records
│   └── memory/                       # Binding rules & environment notes
├── packaging/
│   ├── lumara.spec                   # How PyInstaller builds Lumara.exe
│   ├── logo.png                      # The Lumara logo
│   ├── make_icon.py                  # Makes the icon from the logo
│   └── assets/                       # App icon & bundled read-only files
├── scripts/
│   ├── smoke-exe.ps1                 # Runs the smoke test of Lumara.exe
│   └── check-*.{ps1,sh}              # Check layer boundaries & the workflow
├── src/
│   └── lumara/
│       ├── __main__.py               # `python -m lumara` launcher
│       ├── app.py                    # Composition root, main window
│       ├── command_line.py           # Command-line options
│       ├── smoke.py                  # The checks behind --headless-smoke
│       ├── engine/                   # Pure Python domain core (NO GUI, SQL, or network)
│       │   ├── models/               # Frozen dataclasses & Enums per area
│       │   │   └── users.py          # Who can sign in, roles & rules for usernames
│       │   ├── ports/                # Protocol interfaces that adapters implement
│       │   ├── customers.py          # People, companies, relationships & duplicates
│       │   ├── cases.py              # Ownership, next actions, closing & reopening
│       │   ├── pipelines.py          # Stages & allowed moves
│       │   ├── engagements.py        # Periodic work & custom result fields
│       │   ├── deadlines.py          # Response deadlines & aging
│       │   ├── scheduling.py         # Customer update calls & calendar
│       │   ├── documents.py          # Versions, requests & retention
│       │   ├── questionnaires.py     # Templates, sends, answers & review
│       │   ├── messages.py           # Merge tags, preferences & delivery states
│       │   ├── automation.py         # Triggers, conditions, actions & due jobs
│       │   ├── packs.py              # Industry pack validation & install
│       │   ├── permissions.py        # Roles & record visibility
│       │   ├── users.py              # Adds, changes & turns off the people who can sign in
│       │   ├── input_errors.py       # What is wrong with a field that the user has typed
│       │   ├── passwords.py          # Stored form of passwords & rules for new ones
│       │   ├── sign_in.py            # First administrator, sign-in & pause after wrong tries
│       │   ├── settings.py           # Settings for one computer & their allowed values
│       │   ├── settings_editor.py    # Changes one setting & keeps all others
│       │   ├── records.py            # ID, times & version of stored records, storage errors
│       │   └── reports.py            # Totals, trends & safe CSV rows
│       ├── adapters/                 # Implementations of engine ports
│       │   ├── database/             # SQLAlchemy Core connection, tables, storage & upgrades
│       │   ├── runtime/              # Data folders, settings file, logs, clock & screen
│       │   ├── files/                # Encrypted local vault
│       │   ├── mail/                 # SMTP, IMAP & Dry-Run mail
│       │   ├── sms/                  # Twilio & Dry-Run SMS
│       │   ├── pdf/                  # Form writer, form reader & final PDF
│       │   └── secrets/              # Windows Credential Manager
│       ├── packs/                    # Bundled General & Tax Practice pack data
│       └── ui/                       # Thin Tkinter / ttk presentation layer
│           ├── sign_in_window.py     # First start, sign-in & new password
│           ├── main_window.py        # Connects the sidebar, tabs & status bar
│           ├── sidebar.py            # List of all areas
│           ├── record_tabs.py        # Open records in tabs
│           ├── status_bar.py         # Last message, running job & Cancel
│           ├── worker.py             # Background threads + Queue + root.after + cancel
│           ├── errors.py             # Messages about unexpected errors & failed starts
│           ├── theme.py              # Applies a theme to all open windows
│           ├── palettes.py           # Light & dark colors
│           ├── styles.py             # ttk styles of the normal widgets
│           ├── window_styles.py      # ttk styles of the sidebar, status bar & titles
│           ├── texts.py              # Shortens long texts
│           ├── widgets/              # Shared tables, forms, dialogs & drop targets
│           └── views/                # One module or package per area
└── tests/
    ├── test_architecture_guardrails.py  # AST checks: layers, function & module size
    ├── contracts/                       # One test suite run against every database adapter
    ├── fixtures/                        # Made-up customers, PDFs & mail messages
    ├── conftest.py                      # Temporary data folder, hidden windows & time limits
    ├── form_robot.py                    # Types & reads in a window like a person
    ├── fakes.py                         # Fixed clock & other stand-ins for the outside world
    ├── real_starts.py                   # Starts Lumara as a program of its own
    ├── running_exe.py                   # Starts Lumara.exe & uses its windows
    ├── exe_checks.py                    # Checks Lumara.exe like a user, after a build
    └── test_*.py                        # Deterministic unit & headless Tk smoke tests
```

---

## Non-Blocking Desktop Concurrency & Scheduled Jobs

Tkinter requires all UI updates to happen on the main thread. Sending mail, reading an inbox, building PDFs, and indexing documents run on background threads, and results return through a thread-safe `queue.Queue` polled with `root.after(...)`.

The same workers run Lumara's scheduled jobs. A job runner checks for due work every minute while the application is open and catches up at launch. Each job has a unique key, so catching up never sends the same alert twice.

```mermaid
sequenceDiagram
    actor User
    participant UI as Tkinter Main Thread
    participant CTRL as WorkerController
    participant SVC as Engine Service (Worker Thread)
    participant DB as Database
    participant MAIL as Mail or SMS Provider

    User->>UI: Move case to "Waiting on Customer"
    UI->>CTRL: submit_job(change_stage)
    CTRL->>SVC: Run on worker thread
    SVC->>DB: Save stage, timeline entry and queued message together
    SVC->>CTRL: Push result to Queue
    UI->>CTRL: Poll Queue via root.after
    UI->>User: Show new stage and "Message pending"

    loop Every minute while Lumara is open
        CTRL->>SVC: Run due jobs
        SVC->>DB: Claim next pending message
        SVC->>SVC: Recheck preference, address and case
        alt Still valid
            SVC->>MAIL: Send
            MAIL-->>SVC: Accepted or error
            SVC->>DB: Save Accepted, retry time or Failed
        else Outdated
            SVC->>DB: Save Skipped with the reason
        end
        SVC->>CTRL: Push status to Queue
    end
```

---

## Local Database Today, Remote Database Later

Lumara starts with one local SQLite database (`lumara.db`, `WAL` journal mode) and ends with a **remote PostgreSQL database** shared by the whole team. The remote move is one of the last phases, so the early milestones follow rules that keep it affordable:

| Rule From Day One | Why It Matters Later |
|---|---|
| **Storage port** | Services never see SQL. A PostgreSQL adapter can replace the SQLite adapter. |
| **SQLAlchemy Core tables** | One table definition and query style serves both databases. |
| **UUID keys** | Records created on different PCs never share an ID. |
| **UTC timestamps** | Staff in different time zones see the same order of events. |
| **`row_version` on every record** | Two people editing the same record get a conflict warning instead of a silent overwrite. |
| **Shared contract tests** | The same test suite must pass on both databases before the switch. |
| **Files behind a port** | The document vault can move to remote storage along with the database. |

### Core Schema

Every table also has `created_at`, `updated_at`, and `row_version`. Smaller tables, such as tags and saved views, are left out.

```mermaid
erDiagram
    USERS {
        TEXT id PK
        TEXT username UK
        TEXT full_name
        TEXT role
        TEXT password_hash
        INTEGER must_change_password
        INTEGER is_active
    }

    CUSTOMERS {
        TEXT id PK
        TEXT kind
        TEXT display_name
        TEXT email
        TEXT phone
        TEXT preferred_channel
        INTEGER update_every_days
        TEXT owner_id FK
    }

    CUSTOMER_LINKS {
        TEXT id PK
        TEXT from_customer_id FK
        TEXT to_customer_id FK
        TEXT relationship
    }

    PIPELINE_STAGES {
        TEXT id PK
        TEXT pipeline_id FK
        TEXT name
        TEXT category
        INTEGER position
    }

    ENGAGEMENTS {
        TEXT id PK
        TEXT customer_id FK
        TEXT engagement_type
        TEXT period
        TEXT status
    }

    CASES {
        TEXT id PK
        TEXT customer_id FK
        TEXT engagement_id FK
        TEXT stage_id FK
        TEXT owner_id FK
        TEXT subject
        TEXT priority
        TEXT next_action_on
        TEXT respond_by
        TEXT closed_at
    }

    CASE_TASKS {
        TEXT id PK
        TEXT case_id FK
        TEXT title
        TEXT completed_at
    }

    ACTIVITIES {
        TEXT id PK
        TEXT customer_id FK
        TEXT case_id FK
        TEXT author_id FK
        TEXT kind
        TEXT body
    }

    APPOINTMENTS {
        TEXT id PK
        TEXT customer_id FK
        TEXT case_id FK
        TEXT scheduled_on
        TEXT completed_at
    }

    DOCUMENTS {
        TEXT id PK
        TEXT customer_id FK
        TEXT case_id FK
        TEXT document_type
        TEXT title
        INTEGER is_sensitive
    }

    DOCUMENT_VERSIONS {
        TEXT id PK
        TEXT document_id FK
        INTEGER version_number
        TEXT sha256
        TEXT storage_key
    }

    DOCUMENT_REQUESTS {
        TEXT id PK
        TEXT customer_id FK
        TEXT engagement_id FK
        TEXT document_id FK
        TEXT document_type
        TEXT status
    }

    QUESTIONNAIRE_TEMPLATES {
        TEXT id PK
        TEXT name
        TEXT questions_json
    }

    QUESTIONNAIRE_SENDS {
        TEXT id PK
        TEXT reference_id UK
        TEXT template_id FK
        TEXT customer_id FK
        TEXT status
        TEXT answers_json
    }

    DELIVERIES {
        TEXT id PK
        TEXT unique_key UK
        TEXT customer_id FK
        TEXT case_id FK
        TEXT channel
        TEXT state
        INTEGER attempts
        TEXT next_attempt_at
    }

    PAYMENTS {
        TEXT id PK
        TEXT customer_id FK
        TEXT engagement_id FK
        INTEGER amount_cents
        TEXT paid_on
    }

    AUDIT_LOG {
        TEXT id PK
        TEXT user_id FK
        TEXT record_type
        TEXT record_id
        TEXT changes_json
    }

    USERS ||--o{ CUSTOMERS : "owns"
    USERS ||--o{ CASES : "owns"
    USERS ||--o{ AUDIT_LOG : "makes changes"
    CUSTOMERS ||--o{ CUSTOMER_LINKS : "is related to"
    CUSTOMERS ||--o{ ENGAGEMENTS : "has"
    CUSTOMERS ||--o{ CASES : "has"
    CUSTOMERS ||--o{ ACTIVITIES : "has timeline"
    CUSTOMERS ||--o{ APPOINTMENTS : "has calls"
    CUSTOMERS ||--o{ DOCUMENTS : "has files"
    CUSTOMERS ||--o{ DOCUMENT_REQUESTS : "is asked for"
    CUSTOMERS ||--o{ QUESTIONNAIRE_SENDS : "receives"
    CUSTOMERS ||--o{ DELIVERIES : "is sent"
    CUSTOMERS ||--o{ PAYMENTS : "makes"
    PIPELINE_STAGES ||--o{ CASES : "holds"
    ENGAGEMENTS |o--o{ CASES : "is worked through"
    CASES ||--o{ CASE_TASKS : "contains"
    DOCUMENTS ||--|{ DOCUMENT_VERSIONS : "keeps"
    DOCUMENTS |o--o{ DOCUMENT_REQUESTS : "satisfies"
    QUESTIONNAIRE_TEMPLATES ||--o{ QUESTIONNAIRE_SENDS : "is used for"
```

The activity timeline and `AUDIT_LOG` are append-only. Database upgrades run automatically at launch, after Lumara saves a backup.

---

## Security & Privacy

Lumara will hold private customer information, including tax documents, so protection is part of the early milestones.

| Area | Protection |
|---|---|
| **Sign-in** | Individual user accounts with salted `scrypt` password hashes, a pause after five wrong passwords, Administrator and Staff roles, and automatic locking when idle. |
| **Sensitive Fields & Files** | Encrypted with AES-256-GCM. The key is kept in Windows Credential Manager, with a recovery key for the administrator to store safely elsewhere. |
| **Backups** | Encrypted, verified after creation, and restorable on another PC with the recovery key. |
| **Email & SMS Credentials** | Stored in Windows Credential Manager, never in the database, settings file, or logs. |
| **Logs** | Record IDs, whole numbers, and error types only. Names, message text, and document contents are left out. |
| **CSV Exports** | Values that a spreadsheet could run as a formula are neutralized. |
| **Accountability** | Field-level change history, plus a log of exports, permanent deletions, and permission changes. |

> **Limit of local protection:** While the database is a local file, roles are enforced by the application and not by a server. Basic details such as names and phone numbers are not individually encrypted. Use a separate Windows account for each person and turn on device encryption. Server-side permissions arrive with the remote database.

US tax offices have their own duties under the FTC Safeguards Rule and IRS Publication 4557. Lumara's controls can support a firm's security plan but do not replace one.

---

## Standalone Windows Executable (PyInstaller)

End users will **never need Python, pip, virtual environments, or a terminal** installed. Lumara packages into a standalone Windows executable using a version-controlled `packaging/lumara.spec` file.

```mermaid
flowchart LR
    SRC["Python Source + Lean Dependencies"] --> SPEC["packaging/lumara.spec"]
    ASSETS["Icons, Packs & Static Bundled Assets"] --> SPEC
    SPEC --> PYI["PyInstaller --onefile --windowed"]
    PYI --> EXE["dist/Lumara.exe"]

    EXE --> SMOKE["Automated CI Check: Lumara.exe --headless-smoke"]
    EXE --> RUN["End-User Double-Click (No Python Needed)"]

    RUN --> MEI["Read-Only Bundled Assets via sys._MEIPASS"]
    RUN --> DATA["Writable User Data Dir"]
    DATA --> PORT{"Portable Mode? (data/ beside .exe)"}
    PORT -->|"Yes"| SIB["./data/lumara.db + vault/ + settings.json"]
    PORT -->|"No"| LOCAL["%LOCALAPPDATA%/Lumara/"]
```

### Key PyInstaller Design Guarantees

* **Zero Python Prerequisite:** Bundles the Python runtime, Tcl/Tk (`tkinter`/`ttk`), SQLite, PDF libraries, drag-and-drop support, and TLS certificates inside `Lumara.exe`.
* **Safe Read-Only vs. Writable Paths:** Bundled assets load from `sys._MEIPASS`. Customer data (`lumara.db`, `vault/`, `settings.json`, logs) never touches temporary extraction folders. It defaults to `%LOCALAPPDATA%\Lumara\`, a portable sibling `data/` directory if present, or `LUMARA_DATA_DIR`. A run from source uses `data/` in the repository, so development never opens an installed copy's data. Lumara stops with a message when it cannot find or write to the data folder, read its settings, open its log, or use its database.
* **Data Survives Upgrades:** Replacing `Lumara.exe` leaves customer data in place. Lumara saves a backup before it upgrades the database.
* **Automated Executable Verification:** `scripts/smoke-exe.ps1` runs `dist\Lumara.exe --headless-smoke`, which starts Lumara with a temporary data folder and an invisible window. It reads the bundled files, creates a database, opens every area in both themes, runs a background job, and closes everything, then exits `0`. Any problem exits `1`, also when nothing happens for a minute. The `.exe` has no console, and PowerShell does not wait for such a program. The script therefore waits for it, and prints the result from a report file. The executable is built from Milestone 5 onward, so packaging problems surface early.
* **Checked Like a User Works:** `tests/exe_checks.py` starts the real `Lumara.exe` for a made-up Windows user for whom no Python can be found. It checks where the data is, a portable `data/` folder, a write-protected program folder, a new or moved copy of the program, two windows at once, a damaged database, and that a closed Lumara leaves no temporary files.
* **Built and Tested by GitHub:** Each pull request and each change of `main` builds a new `Lumara.exe` and runs these checks. Then a second computer, which has not built anything and on which no Python can be found, runs the smoke test.

### Download the Newest Build

1. Sign in to GitHub. It offers these files only to people with an account.
2. Open the newest run in the [list of successful runs of `main`](https://github.com/xdkxsquirrel/lumara/actions/workflows/ci.yml?query=branch%3Amain+is%3Asuccess).
3. Click `Lumara-<version>-<commit>` under **Artifacts** on that page, unpack the `.zip` file, and start `Lumara.exe`.

GitHub keeps each build for 14 days. Use only a build of `main`. The others are for testing a change, and can come from anyone who suggests one.

---

## Pythonic Clean Code & Engineering Standards

Lumara enforces **idiomatic, high-discipline Python clean code** (PEP 8, PEP 20, PEP 257, PEP 484), verified mechanically on every pull request:

| Standard | Concrete Rule | Enforcement Mechanism |
|---|---|---|
| **Small Functions** | Hard maximum **35 lines of code** per function/method (target 10–25 lines); cyclomatic complexity <= 8; <= 5 parameters; <= 3 nesting levels. | `ruff` (`C901`, `PLR0913`, `PLR0912`) + AST guardrail test |
| **Small, Cohesive Classes** | Single-responsibility classes; `@dataclass(frozen=True)` for records; `Enum` for states; `typing.Protocol` for ports; modules <= 250 lines target (350 cap). | Code review + AST guardrail test |
| **Strict Static Typing** | `from __future__ import annotations` and full type annotations on every parameter, attribute, and return value. | `mypy src` |
| **Strict Boundary Isolation** | No GUI, SQL, network, or PDF imports inside `engine/`; no SQL, network calls, or business rules inside `ui/`. | `scripts/check-boundary.ps1` + `tests/test_architecture_guardrails.py` |
| **Industry-Neutral Engine** | Tax terms live in pack data, never in `engine/` code. | `scripts/check-boundary.ps1` |
| **Clean Formatting & Idioms** | Consistent formatting, sorted imports, bugbear checks, context managers for all I/O, no bare `except:`, no mutable default args. | `ruff check` & `ruff format --check` |
| **Clear Documentation** | Concise Google-style docstrings, rationale comments on every default timing and limit, and "why" comments on edge cases. | `ruff` (`D`) + PR verification |
| **Offline Deterministic Tests** | A fixed clock, made-up customers, and fake mail and SMS adapters. Tests never contact a real person or service. | `pytest -v` |

---

## Autonomous GitHub Development Workflow

All feature work is decomposed into small, atomic GitHub Issues governed by [`AGENTS.md`](AGENTS.md), [`MILESTONES.md`](MILESTONES.md), [`PROGRESS.md`](PROGRESS.md), and [`.github/ISSUE_TEMPLATE/agent-task.md`](.github/ISSUE_TEMPLATE/agent-task.md). Binding rules and lessons learned are kept in [`docs/memory/`](docs/memory/INDEX.md).

```mermaid
stateDiagram-v2
    state "status:todo" as todo
    state "status:in-progress" as in_progress
    state "status:in-review" as in_review
    state "status:blocked" as blocked
    state "CLOSED (Merged)" as closed

    [*] --> todo : Planner splits one milestone into atomic issues
    todo --> in_progress : Worker locks lowest ready issue (all depends_on CLOSED)
    in_progress --> in_review : Ruff, Mypy, Pytest and boundary checks pass and PR opened
    in_progress --> blocked : External blocker or human decision needed
    blocked --> todo : Human resolves blocker and requeues
    in_review --> closed : Human reviews and merges PR (Closes #N)
    closed --> [*] : Unblocks downstream depends_on issues
```

---

## Implementation Roadmap

The long-term goal is a full customer suite of the kind Salesforce offers: sales, service, marketing, documents, automation, analytics, and a customer portal. Lumara gets there through **88 small milestones in 13 phases**, starting with a plain customer list. [`MILESTONES.md`](MILESTONES.md) lists the scope, dependencies, and exit check for each one.

| Phase | Milestones | Result |
|---|---|---|
| **1. Foundation** | 1–5 | An empty but working `Lumara.exe` with a local database and automated checks. |
| **2. Customer Records** | 6–13 | **Release 0.1:** sign-in, customers, companies, timeline, search, import, and encrypted backups. |
| **3. Work Management** | 14–23 | **Release 0.2:** cases, pipelines, board, engagements, calendar, and dashboards. |
| **4. Document Management** | 24–30 | **Release 0.3:** vault, versions, requests, preview, search, and retention. |
| **5. Questionnaires & Forms** | 31–38 | **Release 0.4:** everything the Questionnaire Studio does, tied to customers. |
| **6. Industry Packs** | 39–42 | **Release 0.5:** Tax Practice pack and import from the earlier programs. |
| **7. Communication & Automation** | 43–51 | **Release 0.6:** reliable email and SMS, reminders, surveys, and custom rules. |
| **8. Reporting & Billing** | 52–57 | **Release 0.7:** covers the original Lumara's features, plus invoices and time tracking. |
| **9. Sales** | 58–63 | **Release 0.8:** leads, opportunities, quotes, forecasts, and contracts. |
| **10. Marketing & Service** | 64–67 | **Release 0.9:** segments, campaigns, team queues, and a knowledge base. |
| **11. Release Hardening** | 68–73 | **Release 1.0:** detailed permissions, privacy tools, help, and a signed installer. |
| **12. Remote Database** | 74–82 | **Release 2.0:** the whole team works from one remote database and file store. |
| **13. Connected Suite** | 83–88 | API, web forms, customer portal, electronic signatures, and integrations. |

---

## Developer Setup, Configuration & Limits

### Email & SMS Accounts

Lumara sends through the office's own accounts, entered in **Settings**:
1. **Email sending:** SMTP host, port, and sign-in. Common providers and relay services such as SendGrid support SMTP.
2. **Email replies (optional):** IMAP host and sign-in, used to collect returned questionnaires.
3. **SMS (optional):** Twilio account and sending number. Customer numbers must use the international format, such as `+12025550123`.

Microsoft 365 no longer accepts password-based IMAP sign-in. Those mailboxes need the account sign-in added in Milestone 45. Until then, import returned PDFs by drag and drop.

### Development Commands (Windows PowerShell)

```powershell
# 1. Create and populate the development virtual environment
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Run quality gates (lint, format, types, unit tests + AST guardrails, boundaries)
.venv\Scripts\python.exe -m ruff check src tests
.venv\Scripts\python.exe -m ruff format --check src tests
.venv\Scripts\python.exe -m mypy src
.venv\Scripts\python.exe -m pytest -v
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-boundary.ps1

# 3. Launch the desktop application from source with separate development data
$env:LUMARA_DATA_DIR = ".scratch\dev-data"
.venv\Scripts\python.exe -m lumara

# Check that this copy works, without a visible window and without your data
.venv\Scripts\python.exe -m lumara --headless-smoke

# 4. Build and smoke-test the standalone Windows executable
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/smoke-exe.ps1
.venv\Scripts\python.exe -m pytest tests/exe_checks.py -v
```

### Known Scope & Limits

* **One PC Until the Remote Database:** Several people can have accounts on the same PC. Do not place `lumara.db` on a network drive or in a synced folder such as OneDrive, because SQLite's `WAL` mode does not work across computers.
* **Messages Need Lumara Open:** Scheduled messages go out while the application is running. Anything missed is handled at the next launch.
* **No Online Forms Yet:** Customers answer with fillable PDFs by email until the web forms and portal milestones.
* **Signature Lines, Not Electronic Signatures:** Final PDFs are ready to print and sign. Electronic signing needs its own milestone and legal review.
* **Not Tax Preparation Software:** Lumara tracks the work around a tax return. It does not calculate or file returns.
* **No Signature Yet:** `Lumara.exe` has no certificate, so Windows can warn about an unknown publisher at the first start. Get the file only from this repository.
* **Windows Only:** macOS and Linux are outside the current scope.
