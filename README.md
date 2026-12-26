# LedgerNest - Commerce Recovery & Continuity Hub

Customers leave carts behind, invoices go unpaid, and important
business data can disappear without warning. LedgerNest is one owner
desk that helps a small shop recover sales, collect payments
professionally, manage pricing changes, and protect its data.

Built for Marrow & Finch, a fictional home-goods shop. Demo data only,
no real clients or results.

![LedgerNest owner desk](screenshot.png)

## What it does

**Invoice reminders without the awkward chase.** Most late payment is
forgetfulness, so reminders escalate gently by days late: a heads-up
3 days before the due date, gentle at 1+ days late, firm at 7+, and a
final notice at 21+ with a clear pay-by date and a payment-plan offer.
Nobody gets reminded more often than every 3 days, paid invoices never
get one, amounts and dates always come from the invoice itself, and a
late fee is only mentioned when the contract actually has one. The
owner desk opens with a morning money report: how much is overdue and
how much is due soon.

**Abandoned cart recovery.** People leave because they got distracted,
compared prices, or were surprised by shipping - not because they said
no. First reminder lands around 10 hours later while interest is warm,
three messages at most, friendly tone naming the item they left, one
clear link back to their saved cart. Stock and purchase status are
checked before every message, low-stock urgency is only used when it is
true, and a discount (10% on high-value carts, free shipping on small
ones) appears only in the last message, so nobody learns to abandon a
cart to get a deal.

**Rate rises that keep clients.** A notice generator for wholesale
clients: value already delivered, value coming next, the new rate and
its exact date in clear figures, and orders booked before that date
stay at the old rate. Notice under 30 days is refused outright; 30 to
90 days is the window.

**Backups you can trust (3-2-1).** Three copies, two kinds of storage,
one offsite and read-only so ransomware cannot rewrite it, each with a
SHA-256 fingerprint. A backup that was never restored is a hope, so
the desk includes a restore test that opens the offsite copy and counts
the rows, and the health check fails until that test is recent. How
often to back up follows two numbers the owner sets: how much data
they can afford to lose, and how long they can afford to be down.

**Security first.** Every database query is parameterized, so user
text is data, never code. Everything a user typed is escaped before it
reaches a page. Every form that changes anything carries a CSRF token,
the session cookie is HttpOnly with SameSite=Lax, GET requests never
change state, and CSP plus HSTS headers go out on every response.

The owner edits prices themselves, pages are light and work on a phone,
and the shop front carries proper titles and descriptions for search.

## Run it

Python 3, no packages to install.

    python3 app.py

Open http://127.0.0.1:8000 - owner desk login is `owner` / `ledgernest`
(demo password, change it before real use). Messages are written to an
outbox table instead of being sent, so you can read exactly what would
go out. Backup folders under `backups/` stand in for the second disk
and the offsite cloud; in production the offsite path points at real
cloud storage.

## Tests

19 tests cover the reminder ladder, the don't-nag rule, late-fee
wording, cart timing and caps, discount placement, rate-notice notice
periods, the 3-2-1 health check, and injection text being treated as a
literal name.

    python3 -m pytest tests -q

## Layout

- `logic.py` - the pure rules, no database or web code
- `store.py` - SQLite storage, parameterized queries, demo seed data
- `app.py` - the web pages and owner actions
- `tests/test_ledgernest.py`
