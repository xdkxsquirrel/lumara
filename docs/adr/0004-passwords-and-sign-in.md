# ADR-0004: Scrypt Passwords, and a Short Pause Instead of a Locked Account

* **Status:** Accepted
* **Date:** 2027-01-01
* **Related Tasks / PRs:** `#63`, used by `#64` to `#69`

## Context
Several people of an office can use the same computer, and each customer belongs to one of them. Lumara must know who is using it, also without a network. Two kinds of attack matter:

* **Somebody at the window** tries the password of a colleague. They can make only a few tries, by hand.
* **Somebody with a copy of the database file**, for example from a stolen backup, tries millions of passwords with a program. They do not need Lumara for this, so only the stored form of a password slows them down.

## Decision
* **Passwords are stored with `scrypt`** from Python's own library, with a cost of 2^17, a block size of 8, and one part. OWASP recommends these numbers when Argon2id is not available. Each try needs 128 MB and took 0.29 seconds on a fast desktop computer. Another thread never had to wait for more than 2 milliseconds meanwhile, so a window stays usable.
* **The stored text has its numbers**, a random salt of 16 bytes (the minimum of NIST SP 800-132), and the key of 32 bytes. A later version can raise the cost. It then replaces an old hash after the next sign-in, because only then is the password known.
* **A new password needs 12 to 200 characters, 5 different ones, and must not contain the username.** There is no rule for digits or symbols. NIST SP 800-63B-4 forbids such rules, because people then choose patterns. Usernames with fewer than four letters are left out, because "ed" is a part of many words.
* **Five wrong passwords in a row start a pause of 30 seconds**, and so does each further one. The count belongs to the username, whether it exists or not, and the sign-in, the lock, and the change of a password share it.
* **Nobody learns which usernames exist.** An unknown one gets the same message, the same calculation, and the same pause. Only the right password tells that an account is turned off.
* **Passwords are checked one at a time.** Two checks at the same moment could otherwise both count as the fifth one.
* **The log has only user IDs.** People sometimes type their password into the field for the username, so a failed sign-in is logged without it.

## Alternatives Considered
* **Argon2id:** It is the first choice of OWASP. It would be another library in the `.exe`, only for this. Because the stored text begins with the name of the method, a later version can still change to it.
* **PBKDF2:** It needs almost no memory, so a graphics card can try many passwords at the same time.
* **Locking an account after too many tries:** Anybody could lock out a colleague, or the only administrator, for good.
* **Storing the count:** A new start of Lumara would not end the pause. But it does not stop an attacker with a copy of the file, and a pause could be started again and again for somebody else.
* **Signing in with the Windows account:** Many small offices share one Windows account.

## Consequences
* **Positive:** There is no extra library, and nobody can lock out a colleague for good.
* **Trade-offs / Risks:**
  * While the database is a local file, Lumara enforces the roles, and not a server. Somebody who can change the file can also replace a hash. Separate Windows accounts and an encrypted disk protect the file.
  * NIST asks for 15 characters when a password is the only proof, as it is here. Lumara asks for 12, because people in an office type it many times a day after the lock. `MIN_PASSWORD_LENGTH` is the only place to change this.
  * Somebody at the window can keep a colleague out for as long as they go on typing wrong passwords, because each one after a pause starts the next one. A new start of Lumara ends it.
  * There is no list of common passwords yet, so "password1234" is accepted.
  * Nobody can restore the password of the only administrator before Milestone 13 adds a recovery key.
* **Guardrails:** `tests/test_passwords.py` checks the real numbers and a known answer of RFC 7914. `tests/test_sign_in.py` checks the limits of the pause, several threads and windows at the same moment, and that no password reaches the log.
