---
name: domain-rules
description: "Binding Lumara rules for cases, contact preferences, deliveries, documents, and industry neutrality"
type: domain-rule
updated: 2026-12-31
---

- **Source of truth:** `README.md`, section "Customer Lifecycle & Working Rules". Change the README first, then the code.
- **Next action required:** An open case cannot be saved without a next action date.
- **Contact preference is binding:** Use the preferred channel only. Never fall back to another channel. A phone preference always becomes a manual follow-up.
- **Uncertain sends are never repeated:** A delivery interrupted while sending becomes `Unknown` and waits for a person to check the provider.
- **Accepted is not delivered:** `Accepted` means the provider took the message. Never label it "Delivered" or "Received".
- **Delivery states:** `Pending`, `Sending`, `Accepted`, `Failed`, `Skipped`, `Unknown`.
- **Document request states:** `Needed`, `Received`, `Waived`.
- **Missing answers stay visible:** A questionnaire with an empty required answer cannot be finalized without a recorded override.
- **Industry neutrality:** The engine contains no tax-specific terms. They live in the Tax Practice pack (enforced by `.ai/boundary-rules.json`).
- **Logs hold no customer data:** Each module that logs uses `LOG = logging.getLogger(__name__)`. The message is literal text, and values are arguments. `SafeFormatter` shows only record IDs, whole numbers, enum members, and error types. Never pass a personal detail, such as a phone number or an amount, as a whole number.
- **Merge tags:** Substitute only whitelisted tags. Never pass staff-written text to a template engine.

**Why:** Most of these rules come from the original Lumara and the questionnaire prototype, where they prevent duplicate messages, lost follow-ups, and data leaks.
**How to apply:** Read before planning or changing anything that touches cases, messages, documents, or questionnaires. Related: [[dev-environment]].
