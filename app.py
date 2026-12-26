"""LedgerNest web app for Marrow & Finch (demo data).

Security habits, on purpose:
- every SQL query parameterized, user text is data, never code
- everything a user typed is escaped before it reaches a page
- a CSRF token on every form that changes anything
- session cookie HttpOnly + SameSite=Lax, GET never changes state
- CSP and HSTS headers on every response
Run: python3 app.py  then open http://127.0.0.1:8000
Owner login: owner / ledgernest (demo only)
"""

import hashlib
import html
import os
import secrets
import shutil
import sqlite3
from datetime import date, timedelta
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

import logic
import store

HERE = os.path.dirname(os.path.abspath(__file__))
SESSIONS = {}  # token -> csrf token; a real deployment uses a session store

CSS = """
body{font-family:Georgia,serif;margin:0;color:#2b2620;background:#faf6ef}
header{background:#2b2620;color:#faf6ef;padding:18px 5%}
header a{color:#e8c98a;text-decoration:none;margin-right:18px}
main{max-width:960px;margin:0 auto;padding:24px 5%}
.card{background:#fff;border:1px solid #e3d9c8;border-radius:10px;
padding:16px 20px;margin:14px 0}
table{width:100%;border-collapse:collapse;font-size:15px}
td,th{padding:8px;border-bottom:1px solid #eee3d0;text-align:left}
button{background:#8a5a2b;color:#fff;border:0;border-radius:6px;
padding:9px 16px;cursor:pointer;font-size:15px}
input,select{padding:8px;border:1px solid #cbbfa8;border-radius:6px}
.warn{color:#9c2b2b}.ok{color:#2e6b34}.small{font-size:13px;color:#6b5f4c}
@media(max-width:640px){table{font-size:13px}td,th{padding:5px}}
"""


def esc(value):
    # User input is text to display, never HTML to run.
    return html.escape(str(value), quote=True)


def page(title, body, description=""):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} | Marrow &amp; Finch</title>
<meta name="description" content="{esc(description)}">
<style>{CSS}</style></head><body>
<header><strong>Marrow &amp; Finch</strong>
<nav><a href="/">Shop</a><a href="/owner">Owner desk</a></nav></header>
<main>{body}</main>
<footer class="small" style="padding:0 5% 30px">Handcrafted home goods,
30-day returns, secure checkout.</footer></body></html>"""


def respond(start_response, body, status="200 OK", extra=None):
    data = body.encode()
    headers = [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(data))),
        ("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'"),
        ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "same-origin"),
    ]
    if extra:
        headers += extra
    start_response(status, headers)
    return [data]


def session_of(environ):
    for part in environ.get("HTTP_COOKIE", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "ledgernest_session" and value in SESSIONS:
            return value
    return None


def form(environ):
    length = int(environ.get("CONTENT_LENGTH") or 0)
    raw = environ["wsgi.input"].read(length).decode()
    return {k: v[0] for k, v in parse_qs(raw).items()}


def csrf_ok(environ, fields):
    token = session_of(environ)
    return bool(token) and secrets.compare_digest(
        fields.get("csrf", ""), SESSIONS[token])


def csrf_field(environ):
    return (f'<input type="hidden" name="csrf" '
            f'value="{SESSIONS[session_of(environ)]}">')


def home(conn):
    items = ""
    for p in store.rows(conn, "products"):
        stock = (f"{p['stock']} in stock" if p["stock"]
                 else "sold out for now")
        items += (f"<tr><td>{esc(p['name'])}</td>"
                  f"<td>${p['price']:,.2f}</td><td>{stock}</td></tr>")
    body = f"""
<h1>Home goods made by hand</h1>
<p>Stoneware, linen and brass from small workshops. If you leave a
cart behind we save it and send one friendly reminder, never a flood.</p>
<div class="card"><table><tr><th>Piece</th><th>Price</th><th>Stock</th></tr>
{items}</table></div>
<p class="small">Demo shop. The real work happens on the
<a href="/owner">owner desk</a>: invoice reminders, cart recovery,
rate notices and tested backups.</p>"""
    return page("Handcrafted home goods", body,
                "Marrow & Finch handcrafted home goods: stoneware, "
                "linen, brass, 30-day returns, secure checkout.")


def cart_return(conn, token):
    row = conn.execute("SELECT * FROM carts WHERE token = ?",
                       (token,)).fetchone()
    if row is None:
        return None
    cart = dict(row)
    body = f"""
<h1>Welcome back, {esc(cart['customer'].split()[0])}</h1>
<div class="card"><p>Your cart is still saved:</p>
<table><tr><th>Item</th><th>Total</th></tr>
<tr><td>{esc(cart['item'])}</td><td>${cart['total']:,.2f}</td></tr></table>
<p class="small">30-day returns. Secure checkout. No account needed.</p>
</div>"""
    return page("Your saved cart", body)


def login_page(message=""):
    note = f'<p class="warn">{esc(message)}</p>' if message else ""
    body = f"""
<h1>Owner desk</h1>{note}
<form method="post" action="/login" class="card">
<label>Username <input name="username" autocomplete="username"></label>
<label>Password <input name="password" type="password"
autocomplete="current-password"></label>
<button>Sign in</button>
<p class="small">Demo login: owner / ledgernest</p></form>"""
    return page("Owner sign in", body)


def owner_page(conn, environ, notice=""):
    today = date.today()
    invoices = store.invoice_dicts(conn)
    report = logic.money_report(invoices, today)
    inv_rows = ""
    for inv in invoices:
        days = (today - inv["due_date"]).days
        stage = logic.reminder_stage(days) if inv["status"] != "paid" else "-"
        inv_rows += (
            f"<tr><td>{esc(inv['number'])}</td><td>{esc(inv['client'])}</td>"
            f"<td>${inv['amount']:,.2f}</td><td>{inv['due_date']}</td>"
            f"<td>{esc(inv['status'])}</td><td>{esc(stage or 'not due')}</td></tr>")
    cart_rows = ""
    for cart in store.rows(conn, "carts"):
        cart_rows += (
            f"<tr><td>{esc(cart['customer'])}</td><td>{esc(cart['item'])}</td>"
            f"<td>${cart['total']:,.2f}</td>"
            f"<td>{logic.cart_segment(cart)}</td>"
            f"<td>{cart['messages_sent']}/3</td>"
            f"<td>{esc(cart['status'])}</td></tr>")
    outbox = store.rows(conn, "outbox")[-8:]
    out_rows = "".join(
        f"<tr><td>{esc(o['kind'])}</td><td>{esc(o['to_addr'])}</td>"
        f"<td>{esc(o['subject'])}</td></tr>" for o in reversed(outbox))
    copies = [dict(r) for r in conn.execute("SELECT * FROM backups")]
    for c in copies:
        c["offsite"] = bool(c["offsite"])
        c["immutable"] = bool(c["immutable"])
    settings = {r["key"]: r["value"] for r in conn.execute(
        "SELECT * FROM settings")}
    last_test = (date.fromisoformat(settings["last_restore_test"])
                 if settings.get("last_restore_test") else None)
    problems = logic.backup_health(copies, last_test, today)
    health = ('<span class="ok">3-2-1 healthy, restore tested '
              f'{esc(last_test)}</span>' if not problems
              else '<span class="warn">' + esc("; ".join(problems)) + "</span>")
    wholesale = store.rows(conn, "wholesale")
    options = "".join(
        f'<option value="{w["id"]}">{esc(w["client"])} '
        f'(now ${w["rate"]:,.2f}/order)</option>' for w in wholesale)
    products = store.rows(conn, "products")
    price_options = "".join(
        f'<option value="{p["id"]}">{esc(p["name"])}</option>'
        for p in products)
    csrf = csrf_field(environ)
    note = f'<div class="card"><strong>{esc(notice)}</strong></div>' if notice else ""
    body = f"""
<h1>Owner desk</h1>{note}
<div class="card"><h2>Morning money report</h2>
<p>{report['overdue_count']} invoices overdue,
<strong>${report['overdue_total']:,.2f}</strong> waiting.
{report['due_soon_count']} due in the next 3 days
(${report['due_soon_total']:,.2f}).</p>
<form method="post" action="/owner/remind">{csrf}
<button>Run today's invoice reminders</button></form>
<table><tr><th>Invoice</th><th>Client</th><th>Amount</th><th>Due</th>
<th>Status</th><th>Stage today</th></tr>{inv_rows}</table></div>

<div class="card"><h2>Abandoned carts</h2>
<form method="post" action="/owner/recover">{csrf}
<button>Run cart recovery</button></form>
<table><tr><th>Customer</th><th>Item</th><th>Total</th><th>Segment</th>
<th>Messages</th><th>Status</th></tr>{cart_rows}</table></div>

<div class="card"><h2>Rate rise notice</h2>
<form method="post" action="/owner/rate-notice">{csrf}
<label>Client <select name="client_id">{options}</select></label>
<label>New rate $ <input name="new_rate" type="number" step="0.50"
min="1" required></label>
<label>Effective in days <input name="notice_days" type="number"
min="30" max="90" value="60" required></label>
<button>Write the notice</button></form>
<p class="small">30 to 90 days notice. Orders booked before the date
keep the old rate.</p></div>

<div class="card"><h2>Backups, 3-2-1</h2>
<p>{health}</p>
<p class="small">We can afford to lose {esc(settings.get('rpo_hours'))}
hours of data and be down {esc(settings.get('rto_hours'))} hours,
so backups run daily and one copy lives offsite, read-only.</p>
<form method="post" action="/owner/backup">{csrf}
<button>Back up now (3 copies)</button></form>
<form method="post" action="/owner/restore-test">{csrf}
<button>Test a restore</button></form></div>

<div class="card"><h2>Your prices</h2>
<form method="post" action="/owner/price">{csrf}
<label>Piece <select name="product_id">{price_options}</select></label>
<label>New price $ <input name="price" type="number" step="0.01"
min="0" required></label>
<button>Update price</button></form></div>

<div class="card"><h2>Outbox (latest)</h2>
<table><tr><th>Kind</th><th>To</th><th>Subject</th></tr>{out_rows}</table>
<p class="small">Demo: messages are written to the outbox, not sent.</p></div>
<form method="post" action="/logout">{csrf}<button>Sign out</button></form>"""
    return page("Owner desk", body)


def run_reminders(conn):
    today = date.today()
    sent = 0
    for inv in store.invoice_dicts(conn):
        if not logic.due_for_reminder(inv, today):
            continue
        stage = logic.reminder_stage((today - inv["due_date"]).days)
        subject, body = logic.reminder_text(inv, stage, today)
        conn.execute(
            "INSERT INTO outbox (kind, to_addr, subject, body, created)"
            " VALUES (?, ?, ?, ?, ?)",
            (f"invoice-{stage}", inv["email"], subject, body,
             today.isoformat()))
        conn.execute("UPDATE invoices SET last_reminded = ? WHERE id = ?",
                     (today.isoformat(), inv["id"]))
        sent += 1
    conn.commit()
    return sent


def run_recovery(conn):
    sent = 0
    for cart in store.rows(conn, "carts"):
        step = logic.cart_next_message(cart, cart["abandoned_hours_ago"])
        if step is None:
            continue
        subject, body = logic.cart_message_text(cart, step)
        conn.execute(
            "INSERT INTO outbox (kind, to_addr, subject, body, created)"
            " VALUES (?, ?, ?, ?, ?)",
            (f"cart-{step}", cart["email"], subject, body,
             date.today().isoformat()))
        conn.execute(
            "UPDATE carts SET messages_sent = messages_sent + 1 WHERE id = ?",
            (cart["id"],))
        sent += 1
    conn.commit()
    return sent


def run_backup(conn):
    """Three copies, two kinds of storage, one offsite and read-only.

    Demo folders stand in for the second disk and the offsite cloud;
    in production the offsite path points at real cloud storage.
    """
    stamp = date.today().isoformat()
    targets = [
        ("Server disk", "ssd", 0, 0, os.path.join(HERE, "backups", "local")),
        ("External drive", "hdd", 0, 0, os.path.join(HERE, "backups", "drive")),
        ("Offsite cloud (read-only)", "cloud", 1, 1,
         os.path.join(HERE, "backups", "offsite")),
    ]
    conn.commit()  # flush before copying the file
    for label, media, offsite, immutable, folder in targets:
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, f"ledgernest-{stamp}.db")
        if os.path.exists(dest):
            os.chmod(dest, 0o644)
        shutil.copyfile(store.DB_PATH, dest)
        digest = hashlib.sha256(open(dest, "rb").read()).hexdigest()
        if immutable:
            os.chmod(dest, 0o444)  # ransomware cannot rewrite this copy
        conn.execute(
            "INSERT INTO backups (label, media, offsite, immutable,"
            " sha256, created) VALUES (?, ?, ?, ?, ?, ?)",
            (label, media, offsite, immutable, digest, stamp))
    conn.commit()
    return len(targets)


def restore_test(conn):
    """Restore the offsite copy into a scratch database and count rows.
    A backup that was never restored is a hope, not a backup."""
    folder = os.path.join(HERE, "backups", "offsite")
    files = sorted(f for f in os.listdir(folder) if f.endswith(".db")) \
        if os.path.isdir(folder) else []
    if not files:
        return None
    scratch = os.path.join(HERE, "backups", "restore-check.db")
    shutil.copyfile(os.path.join(folder, files[-1]), scratch)
    check = sqlite3.connect(scratch)
    counts = {t: check.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("products", "invoices", "carts")}
    check.close()
    os.remove(scratch)
    conn.execute("UPDATE settings SET value = ? WHERE key = ?",
                 (date.today().isoformat(), "last_restore_test"))
    conn.commit()
    return counts


def application(environ, start_response):
    conn = store.init_db()
    method, path = environ["REQUEST_METHOD"], environ["PATH_INFO"]

    if path == "/" and method == "GET":
        return respond(start_response, home(conn))
    if path.startswith("/cart/") and method == "GET":
        found = cart_return(conn, path.split("/cart/", 1)[1])
        if found:
            return respond(start_response, found)
        return respond(start_response, page("Not found",
                                            "<h1>Cart not found</h1>"),
                       "404 Not Found")
    if path == "/login" and method == "GET":
        return respond(start_response, login_page())
    if path == "/login" and method == "POST":
        fields = form(environ)
        if (fields.get("username") == store.OWNER_USER
                and store.check_password(fields.get("password", ""))):
            token = secrets.token_urlsafe(32)
            SESSIONS[token] = secrets.token_urlsafe(32)
            cookie = (f"ledgernest_session={token}; HttpOnly; "
                      "SameSite=Lax; Path=/")
            return respond(start_response, owner_page(conn, {
                **environ, "HTTP_COOKIE": cookie}),
                extra=[("Set-Cookie", cookie)])
        return respond(start_response,
                       login_page("Wrong username or password."),
                       "401 Unauthorized")

    # Everything below needs the owner session. GET only reads.
    if not session_of(environ):
        return respond(start_response, login_page("Please sign in first."),
                       "401 Unauthorized")
    if path == "/owner" and method == "GET":
        return respond(start_response, owner_page(conn, environ))
    if method != "POST":
        return respond(start_response, page("Not found", "<h1>Not found</h1>"),
                       "404 Not Found")
    fields = form(environ)
    if not csrf_ok(environ, fields):
        return respond(start_response,
                       page("Blocked", "<h1>Request blocked</h1>"
                            "<p>That form did not come from this site.</p>"),
                       "403 Forbidden")
    if path == "/logout":
        SESSIONS.pop(session_of(environ), None)
        return respond(start_response, home(conn),
                       extra=[("Set-Cookie",
                               "ledgernest_session=; Max-Age=0; Path=/")])
    if path == "/owner/remind":
        sent = run_reminders(conn)
        return respond(start_response, owner_page(
            conn, environ, f"{sent} invoice reminders written to the outbox. "
            "Paid and recently-reminded clients were skipped."))
    if path == "/owner/recover":
        sent = run_recovery(conn)
        return respond(start_response, owner_page(
            conn, environ, f"{sent} cart recovery messages written. "
            "Out-of-stock and already-bought carts were skipped."))
    if path == "/owner/rate-notice":
        row = conn.execute("SELECT * FROM wholesale WHERE id = ?",
                           (fields.get("client_id"),)).fetchone()
        try:
            letter = logic.rate_notice(
                row["client"], row["rate"], float(fields["new_rate"]),
                date.today() + timedelta(days=int(fields["notice_days"])),
                date.today(), row["value_done"], row["value_next"])
        except (ValueError, TypeError) as err:
            return respond(start_response,
                           owner_page(conn, environ, str(err)))
        conn.execute(
            "INSERT INTO outbox (kind, to_addr, subject, body, created)"
            " VALUES (?, ?, ?, ?, ?)",
            ("rate-notice", row["client"], "A change to our rate",
             letter, date.today().isoformat()))
        conn.commit()
        body = (f"<h1>Rate notice ready</h1><div class='card'>"
                f"<pre style='white-space:pre-wrap'>{esc(letter)}</pre></div>"
                f"<p><a href='/owner'>Back to the owner desk</a></p>")
        return respond(start_response, page("Rate notice", body))
    if path == "/owner/backup":
        made = run_backup(conn)
        return respond(start_response, owner_page(
            conn, environ, f"{made} backup copies written: server disk, "
            "external drive, offsite read-only. Now test a restore."))
    if path == "/owner/restore-test":
        counts = restore_test(conn)
        if counts is None:
            return respond(start_response, owner_page(
                conn, environ, "No offsite backup yet. Back up first."))
        return respond(start_response, owner_page(
            conn, environ,
            f"Restore tested from the offsite copy: {counts['products']} "
            f"products, {counts['invoices']} invoices, {counts['carts']} "
            "carts all readable."))
    if path == "/owner/price":
        conn.execute("UPDATE products SET price = ? WHERE id = ?",
                     (float(fields["price"]), fields["product_id"]))
        conn.commit()
        return respond(start_response,
                       owner_page(conn, environ, "Price updated."))
    return respond(start_response, page("Not found", "<h1>Not found</h1>"),
                   "404 Not Found")


if __name__ == "__main__":
    store.init_db()
    print("LedgerNest on http://127.0.0.1:8000 (owner / ledgernest)")
    make_server("127.0.0.1", 8000, application).serve_forever()
