# Lumara Milestones / Epics

The ordered plan for building Lumara, from an empty window to a full customer suite. [`README.md`](README.md) describes the finished product. This file says what gets built, in what order, and how to tell that each part is done.

**88 milestones in 13 phases.** Each one is small: about 3 to 6 GitHub Issues, and each issue fits in one agent session ([`AGENTS.md`](AGENTS.md), Section 3.1).

## How to Use This List

1. **Plan one milestone at a time.** Use the `plan-epic` skill to split the next milestone into issues, and review them before work starts. Later milestones will change as you learn from earlier ones.
2. **Use the epic slug as the GitHub label**, for example `epic:contacts`.
3. **Check the Needs column.** It lists the milestones that must be finished first. Anything they depend on is assumed.
4. **Stop at any release.** Phases 2 to 12 each end with a release that is useful without the later ones.

### Every Milestone Is Done When

* Its own exit check below is covered by an automated test.
* Lint, format, type, boundary, and full test runs pass with no warnings.
* From Milestone 5 onward, `scripts/smoke-exe.ps1` exits `0` for the built `dist\Lumara.exe`.
* `PROGRESS.md` lists the new interfaces.

---

## Phase 1 — Foundation

An empty but working application, packaged from the start.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 1 | **Project Scaffold**<br>`epic:project-scaffold` | `pyproject.toml`, `src/lumara/` layout, Ruff, Mypy, Pytest, AST guardrail tests, Python CI job on Windows | CI passes on an empty package, and a planted violation of each guardrail fails | — |
| 2 | **Paths, Settings & Logs**<br>`epic:runtime-paths` | Source and frozen paths, `LUMARA_DATA_DIR`, portable `data/` folder, `settings.json`, rotating logs | Each data location is chosen correctly, and nothing is written beside bundled assets | 1 |
| 3 | **Local Database**<br>`epic:local-database` | SQLite in `WAL` mode, SQLAlchemy Core tables, numbered upgrades, UUID keys, `row_version`, repository contract tests | An old test database upgrades without data loss, and a stale edit is rejected | 2 |
| 4 | **Application Window**<br>`epic:app-shell` | Main window, sidebar, record tabs, light and dark themes, background worker, error dialog, status bar | A slow background job leaves the window responsive and can be cancelled | 2 |
| 5 | **Standalone `.exe`**<br>`epic:standalone-exe` | PyInstaller spec, icon, version details, `--headless-smoke`, CI build | `Lumara.exe` passes its smoke test on a Windows test machine with Python hidden from it | 3, 4 |

---

## Phase 2 — Customer Records

**Release 0.1:** a safe, searchable customer book.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 6 | **Users & Sign-In**<br>`epic:sign-in` | First-run administrator setup, hashed passwords, Administrator and Staff roles, idle lock | A wrong password is refused, and staff cannot open administrator settings | 5 |
| 7 | **People**<br>`epic:contacts` | Customer list, create, edit, and archive, owner, preferred contact channel, phone and email checks | Staff see only their own customers, and an SMS preference needs a valid number | 6 |
| 8 | **Companies & Relationships**<br>`epic:companies` | Company customers, links such as employee, owner, and spouse, related-customer panel | One person can be linked to two companies and a spouse, and appears on each record | 7 |
| 9 | **Notes & Timeline**<br>`epic:activity-timeline` | Log calls, emails, SMS, meetings, and internal notes in an append-only timeline | Entries appear newest first with their author and cannot be edited afterwards | 7 |
| 10 | **Search & Saved Views**<br>`epic:search-views` | Global search box, list filters, sorting, saved views | Results never include a record the user may not see | 8, 9 |
| 11 | **CSV Import & Export**<br>`epic:import-export` | Column matching, preview, duplicate warning, error report, formula-safe export | A file with bad rows imports the good ones and reports every rejected row | 8 |
| 12 | **Backup & Restore**<br>`epic:backup-restore` | Manual and scheduled backups, check after saving, restore screen, automatic backup before upgrades | A restored backup matches the original, and a damaged backup is refused | 6 |
| 13 | **Data Protection**<br>`epic:data-protection` | Encrypted sensitive fields and backups, recovery key, Windows Credential Manager storage | A backup opens on another PC with the recovery key and fails without it | 12 |

---

## Phase 3 — Work Management

**Release 0.2:** the team can run its daily work in Lumara.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 14 | **Cases**<br>`epic:cases` | Case record, priority, owner, required next action, automatic assignment, onboarding case for new customers, queue | An open case without a next action date cannot be saved | 9 |
| 15 | **Pipelines & Stages**<br>`epic:pipelines` | Editable stages per type of work, waiting and closed categories, closing and reopening rules | Closing records the time, reopening clears it, and both appear on the timeline | 14 |
| 16 | **Case Tasks**<br>`epic:case-tasks` | Tasks with order, completion, and progress, reusable task lists | Progress is correct after adding, completing, and removing tasks | 14 |
| 17 | **Kanban Board**<br>`epic:kanban-board` | Column per stage, drag to move, keyboard moves, filters, card badges | Moving a card applies the same rules as editing the case | 15, 16 |
| 18 | **Custom Fields**<br>`epic:custom-fields` | Text, number, money, date, choice, and checkbox fields on customers and cases, used in filters and export | An administrator adds a field and it can be filled, filtered, and exported without a code change | 10, 11, 14 |
| 19 | **Engagements**<br>`epic:engagements` | Work with a type, period, status, and custom result fields, linked to cases | The same engagement type and period cannot be added twice for one customer | 15, 18 |
| 20 | **Deadlines & Aging**<br>`epic:deadlines` | Response deadlines by priority, aging flag, overdue filters | Tests with a fixed clock pass just before, at, and after each limit | 15 |
| 21 | **Calendar & Calls**<br>`epic:calendar` | Month view, next 14 days, manual calls, regular update calls 60 days ahead | Closing a case removes its future calls and keeps the completed ones | 15 |
| 22 | **Change History**<br>`epic:audit-trail` | Before and after values for customers, cases, and engagements, history panel | Every saved change shows who, when, and what, in the same database transaction | 19 |
| 23 | **Home Dashboards**<br>`epic:home-dashboard` | Personal queue, administrator totals, staff workload | Each total matches the list that opens when it is clicked | 20, 21 |

---

## Phase 4 — Document Management

**Release 0.3:** customer files live with the customer.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 24 | **Document Vault**<br>`epic:document-vault` | Add files by drag and drop or picker, encrypted storage, fingerprint check, links to records, vault included in backups | A file returns byte-for-byte identical after backup and restore, and a damaged file is reported | 13, 19 |
| 25 | **Document Library**<br>`epic:document-library` | Types, tags, folders, filters, bulk edits | Filters combine correctly and respect record visibility | 24 |
| 26 | **Versions**<br>`epic:document-versions` | Replace a file, version list, restore an earlier version, in-use marker | Restoring an old version adds a new one and loses nothing | 24 |
| 27 | **Document Requests**<br>`epic:document-requests` | Needed, Received, and Waived checklist, reusable lists, drop a file on a request | A dropped file marks the request received and links the file | 25 |
| 28 | **Preview**<br>`epic:document-preview` | View PDFs and images with page, zoom, and rotate controls | A 200-page PDF opens its first page without freezing the window | 24 |
| 29 | **Text Search**<br>`epic:document-search` | Background text extraction for PDF, Word, and text files, results in global search | A phrase inside a PDF finds it, and a sensitive document is never indexed | 25 |
| 30 | **Retention & Recycle Bin**<br>`epic:document-retention` | Restore deleted files, retention periods, legal hold, permanent deletion log | A file on hold cannot be deleted by a person or by a retention rule | 22, 26 |

---

## Phase 5 — Questionnaires & Forms

**Release 0.4:** everything the Client Questionnaire Workflow Studio does, connected to customers.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 31 | **Questionnaire Builder**<br>`epic:questionnaire-builder` | Five question types, reorder, duplicate, required flags, agreement text, import of Studio JSON templates | Both starter templates from the Studio import and save unchanged | 6 |
| 32 | **Fillable PDF**<br>`epic:fillable-pdf` | AcroForm PDF, unique Reference ID, multiple pages, sample preview | Every question can be read back from a filled test PDF | 31 |
| 33 | **Email Sending**<br>`epic:email-sending` | SMTP settings, connection test, attachments, Dry-Run mode | Dry-Run writes the message to a file and never opens a connection | 13 |
| 34 | **Send Questionnaires**<br>`epic:questionnaire-sending` | Choose customer and template, placeholders, preview, send, tracking | The sent questionnaire and its PDF appear on the customer's timeline | 24, 32, 33 |
| 35 | **Import Replies**<br>`epic:response-import` | Drag and drop or picker, match by Reference ID, highlight missing answers, edit, manual entry | A PDF without form fields explains the problem and opens manual entry | 34 |
| 36 | **Inbox Check**<br>`epic:inbox-import` | IMAP search for replies, attachment limits, list of unmatched replies | Checking the same inbox twice imports each reply once | 35 |
| 37 | **Final Documents**<br>`epic:final-documents` | Read-only PDF with answers, agreement text, and signature and date lines, filed in the vault | The final PDF has no editable fields and is saved as a document version | 26, 35 |
| 38 | **Answers to Records**<br>`epic:answer-mapping` | Link questions to customer, engagement, and custom fields, side-by-side approval | Nothing changes on a record until a person approves it | 35 |

---

## Phase 6 — Industry Packs

**Release 0.5:** ready for a tax office, without becoming tax-only software.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 39 | **Pack Format**<br>`epic:industry-packs` | Versioned pack file, checks, install preview, safe updates, export current setup as a pack | Updating a pack keeps every setting an administrator changed | 27, 37 |
| 40 | **Tax Practice Pack**<br>`epic:tax-pack` | Tax stages, tax return engagement, document types, intake questionnaire, messages | A sample return goes from intake to Filed / Closed with no tax terms in the engine | 38, 39 |
| 41 | **General Services Pack**<br>`epic:general-pack` | A second complete pack, such as for a consulting or bookkeeping office | The same end-to-end test passes with this pack and no code changes | 39 |
| 42 | **Import From Earlier Programs**<br>`epic:legacy-import` | Original Lumara customers, tickets, and returns, plus Studio templates, history, and PDFs | Record counts match the source, and running the import twice adds nothing | 40 |

---

## Phase 7 — Communication & Automation

**Release 0.6:** Lumara follows up on its own.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 43 | **Message Templates**<br>`epic:message-templates` | Categories, fixed merge tags, preview with a real record, send from a case | An unknown tag stays visible and blocks sending until confirmed | 34 |
| 44 | **Delivery Queue**<br>`epic:delivery-queue` | Saved messages, job runner, retries after 1, 2, and 4 minutes, catch-up at launch, delivery log, questionnaire emails moved to the queue | A forced shutdown while sending leads to `Unknown`, never a second send | 43 |
| 45 | **Google & Microsoft Sign-In**<br>`epic:mailbox-sign-in` | Browser sign-in for mailboxes that do not accept passwords, token renewal, sign-out | An expired token renews, and a revoked one asks for sign-in without losing queued mail | 36, 44 |
| 46 | **SMS**<br>`epic:sms-channel` | Twilio settings, number checks, opt-out, Dry-Run | SMS goes only to customers who prefer it and have not opted out | 44 |
| 47 | **Customer Updates**<br>`epic:customer-updates` | Stage changes, weekly updates, closing confirmation, document reminder after 5 days | Each event creates at most one message, and an outdated one is skipped | 20, 27, 44 |
| 48 | **Staff Alerts & Daily Digest**<br>`epic:staff-alerts` | Overdue alerts, waiting alerts, one daily email, in-app notification list | Three days offline produces one digest, not three | 20, 44 |
| 49 | **Satisfaction Surveys**<br>`epic:satisfaction-surveys` | Short questionnaire after closing, score and comment import, manual entry | A case is surveyed once, even after it is reopened and closed again | 36, 47 |
| 50 | **Email Timeline**<br>`epic:email-timeline` | Match incoming email to customers by address, save attachments, ignore list | Email from an unknown address waits for review and is not attached to a guess | 36, 44 |
| 51 | **Automation Rules**<br>`epic:automation-rules` | Trigger, conditions, and actions, test run, run history, loop protection | Two rules that trigger each other stop with a clear error | 47, 48 |

---

## Phase 8 — Reporting & Billing

**Release 0.7:** covers the original Lumara's features and adds billing.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 52 | **Payments**<br>`epic:payments` | Record payments by customer and engagement, corrections, lifetime total | Totals are exact to the cent, and a correction keeps the original entry | 22 |
| 53 | **Standard Reports**<br>`epic:standard-reports` | Six-month closed cases, revenue, and satisfaction, staff workload, charts, CSV and PDF export | Results match hand-calculated test data, including reopened cases | 49, 52 |
| 54 | **Report Builder**<br>`epic:report-builder` | Choose records, fields, filters, grouping, and totals, then save and share | A user's report never includes records that user may not see | 53 |
| 55 | **Dashboard Builder**<br>`epic:dashboard-builder` | Arrange saved reports as tiles and charts per role | Each tile matches its report and opens it | 23, 54 |
| 56 | **Invoices**<br>`epic:invoices` | Line items, sales tax rate, PDF invoice, partial payments, balance due, send by email | Invoice numbers never repeat, and a sent invoice is corrected only by a credit | 37, 44, 52 |
| 57 | **Time Tracking**<br>`epic:time-tracking` | Timer and manual entries on cases, billable flag, weekly view, add time to an invoice | The same time entry cannot be invoiced twice | 56 |

---

## Phase 9 — Sales

**Release 0.8:** win new customers in the same program.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 58 | **Leads**<br>`epic:leads` | Lead list, source, status, conversion to a customer | Conversion keeps the lead's full timeline and warns about duplicates | 11, 15 |
| 59 | **Opportunities**<br>`epic:opportunities` | Sales pipeline, value, expected close date, win and loss reasons, board | A won opportunity can open its onboarding case automatically | 17, 58 |
| 60 | **Products & Prices**<br>`epic:product-catalog` | Services, units, price lists, effective dates | A price change does not alter earlier invoices | 56 |
| 61 | **Quotes**<br>`epic:quotes` | Line items, discounts, versions, PDF, expiry, turn an accepted quote into an invoice | The invoice matches the accepted version exactly | 59, 60 |
| 62 | **Sales Forecast**<br>`epic:sales-forecast` | Weighted pipeline by month and owner, goals, comparison with results | The forecast matches hand-calculated test data | 55, 59 |
| 63 | **Contracts & Renewals**<br>`epic:contracts` | Terms, start and end dates, renewal reminders, linked signed document | A renewal reminder appears once, at the chosen time before the end date | 48, 61 |

---

## Phase 10 — Marketing & Service

**Release 0.9:** reach groups of customers and support them as a team.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 64 | **Segments & Consent**<br>`epic:segments` | Saved customer groups, marketing consent with date and source, do-not-contact list | A customer without consent never appears in a campaign list | 46 |
| 65 | **Campaigns**<br>`epic:campaigns` | Group email or SMS, schedule, sending limits, unsubscribe by reply, results | A paused campaign resumes without contacting anyone twice | 51, 64 |
| 66 | **Team Queues & Escalation**<br>`epic:service-queues` | Teams, shared queues, claim a case, working hours, escalation steps | Overdue time counts only working hours, and each step runs once | 51 |
| 67 | **Knowledge Base**<br>`epic:knowledge-base` | Internal articles, categories, review dates, insert into a message | Search finds an article from a case and inserts the approved version | 29, 43 |

---

## Phase 11 — Release Hardening

**Release 1.0:** dependable enough to hand to an office.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 68 | **Detailed Permissions**<br>`epic:permission-sets` | Custom roles, record sharing, field visibility, export rights | One permission test covers every screen, search, report, and export | 54, 66 |
| 69 | **Data Quality**<br>`epic:data-quality` | Find and merge duplicates, required-field checks, bulk edits with undo | A merge keeps all documents, cases, and history from both records | 30, 58 |
| 70 | **Privacy Tools**<br>`epic:privacy-tools` | Export one customer's data, erase or anonymize, access log | Erasure respects legal holds and reports what was kept and why | 64, 69 |
| 71 | **Speed & Accessibility**<br>`epic:speed-accessibility` | Tests with 25,000 customers, paged lists, full keyboard use, scaling, contrast | Lists and search stay within set time limits on the large test database | 68 |
| 72 | **Help & Onboarding**<br>`epic:in-app-help` | Setup guide, sample data, help topics per screen, printable user guide | A new user reaches a first sent questionnaire in Dry-Run using only the guide | 40, 68 |
| 73 | **Signed Installer & Updates**<br>`epic:signed-installer` | Code signing, installer, update check, rollback, release checklist | An update keeps all data, and a file with a bad signature is refused | 71, 72 |

---

## Phase 12 — Remote Database

**Release 2.0:** the team shares one database hosted elsewhere. This work is split into nine milestones so the local version keeps working until the move is proven.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 74 | **Remote Design Decision**<br>`epic:remote-design` | Architecture Decision Record: direct PostgreSQL or a small service in front, hosting, sign-in, encryption keys, cost | The owner approves the written decision, and a test connection meets its speed and security limits | 73 |
| 75 | **PostgreSQL Adapter**<br>`epic:postgres-adapter` | PostgreSQL repositories, upgrades, search, test database in CI | Every repository contract test passes on both SQLite and PostgreSQL | 74 |
| 76 | **Remote Connection**<br>`epic:remote-connection` | Connection setup, TLS checks, reconnect, offline notice, local or remote choice | Losing the network mid-save never loses or repeats a change | 75 |
| 77 | **Server-Side Permissions**<br>`epic:server-permissions` | Individual server accounts, permissions enforced outside the desktop app, account removal | A staff account connecting without Lumara still cannot read other customers | 76 |
| 78 | **Several People at Once**<br>`epic:multi-user` | Live refresh, edit-conflict screen, who is viewing | Two people editing one record see the conflict, and neither change is lost | 76 |
| 79 | **Shared Job Runner**<br>`epic:shared-jobs` | One active runner, hand-over when a PC closes, always-on option | Five open copies of Lumara send each message once | 77 |
| 80 | **Remote File Storage**<br>`epic:remote-files` | Encrypted remote vault, resumable transfers, local cache, shared key access | An interrupted upload resumes, and its fingerprint matches | 77 |
| 81 | **Move Local Data**<br>`epic:move-to-remote` | Guided move of records and files, check report, way back to local | Counts and fingerprints match, and a failed move leaves the local data unchanged | 78, 79, 80 |
| 82 | **Remote Operations**<br>`epic:remote-operations` | Server backups, restore practice, monitoring, upgrade order, operations guide | A full restore to a new server succeeds by following the guide | 81 |

---

## Phase 13 — Connected Suite

Features that need something online, so they follow the remote database.

| # | Milestone & Epic | Scope | Done When | Needs |
|---:|---|---|---|---|
| 83 | **Public API**<br>`epic:public-api` | Access for other programs, keys with limited rights, rate limits, documentation | An API key can do only what its permissions allow | 82 |
| 84 | **Web Forms**<br>`epic:web-forms` | Online questionnaires, lead forms, survey links, spam protection, expiring links | A form and a fillable PDF with the same answers create the same result | 83 |
| 85 | **Customer Portal**<br>`epic:customer-portal` | Customer sign-in, open requests, secure upload, messages, status | A customer can reach only their own records, and uploads are scanned before staff open them | 84 |
| 86 | **Electronic Signatures**<br>`epic:e-signature` | Legal review, signing provider or built-in flow, signer identity, signed copy and evidence | Changing a signed document is detected, and its signing record is complete | 85 |
| 87 | **Integrations**<br>`epic:integrations` | Calendar sync, accounting export, webhooks, connection status | Each connection can fail, retry, and be removed without affecting the others | 83 |
| 88 | **Staff Web Companion**<br>`epic:web-companion` | Phone-friendly customer lookup, notes, tasks, and photo upload | Changes made on a phone appear in the desktop app under the same permissions | 85 |

---

## Suite Coverage

Where each part of a Salesforce-style suite is covered.

| Suite Area | Milestones |
|---|---|
| **Customer records** | 7–11, 18, 69 |
| **Sales** | 58–63 |
| **Service & support** | 14–23, 48, 66, 67 |
| **Marketing** | 64, 65 |
| **Documents & forms** | 24–38, 86 |
| **Automation** | 44, 47, 48, 51 |
| **Reports & dashboards** | 23, 53–55, 62 |
| **Billing** | 52, 56, 57, 60 |
| **Customization** | 15, 18, 39–41 |
| **Security & privacy** | 6, 13, 22, 68, 70, 77 |
| **Portal, API & integrations** | 83–88 |
