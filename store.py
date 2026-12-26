"""SQLite storage for LedgerNest.

Every query is parameterized: user text travels as data in a slot,
never glued into the SQL string. That one habit kills SQL injection.
"""

import hashlib
import os
import secrets
import sqlite3
from datetime import date, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "ledgernest.db")
OWNER_USER = "owner"
# Demo password is "ledgernest" - change it before any real use.
OWNER_HASH = hashlib.pbkdf2_hmac(
    "sha256", b"ledgernest", b"marrow-finch-salt", 120_000).hex()


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def check_password(password):
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), b"marrow-finch-salt", 120_000).hex()
    return secrets.compare_digest(digest, OWNER_HASH)


def init_db(path=None):
    conn = connect(path)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY, name TEXT, price REAL, stock INTEGER);
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY, number TEXT, client TEXT, email TEXT,
            amount REAL, due_date TEXT, status TEXT, last_reminded TEXT,
            late_fee_in_contract INTEGER);
        CREATE TABLE IF NOT EXISTS carts (
            id INTEGER PRIMARY KEY, token TEXT, customer TEXT, email TEXT,
            item TEXT, total REAL, stock_left INTEGER,
            abandoned_hours_ago REAL, messages_sent INTEGER, status TEXT);
        CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, kind TEXT, to_addr TEXT, subject TEXT,
            body TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS wholesale (
            id INTEGER PRIMARY KEY, client TEXT, rate REAL,
            value_done TEXT, value_next TEXT);
        CREATE TABLE IF NOT EXISTS backups (
            id INTEGER PRIMARY KEY, label TEXT, media TEXT, offsite INTEGER,
            immutable INTEGER, sha256 TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT);
    """)
    if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]:
        conn.commit()
        return conn
    today = date.today()
    products = [
        ("Stoneware dinner set, sand", 148.00, 14),
        ("Linen throw, oat", 64.00, 3),
        ("Brass table lamp", 210.00, 6),
        ("Walnut serving board", 58.00, 0),
        ("Hand-loomed rug 160x230", 420.00, 2),
    ]
    conn.executemany(
        "INSERT INTO products (name, price, stock) VALUES (?, ?, ?)",
        products)
    invoices = [
        # number, client, email, amount, days from today, status,
        # reminded days ago (or None), late fee in contract
        ("INV-1041", "Kwame Mensah", "kwame@example.com", 960.00, -25,
         "open", None, 1),
        ("INV-1044", "Maria Lopez", "maria@example.com", 540.00, -9,
         "open", None, 0),
        ("INV-1047", "Tunde Adeyemi", "tunde@example.com", 310.00, -3,
         "open", None, 0),
        ("INV-1050", "Adaeze Obi", "ada@example.com", 1500.00, 2,
         "open", None, 0),
        ("INV-1051", "Lena Fischer", "lena@example.com", 590.00, -12,
         "open", 1, 1),
        ("INV-1038", "Chen Wei", "chen@example.com", 720.00, -15,
         "paid", None, 0),
        ("INV-1055", "Zara Ahmed", "zara@example.com", 430.00, 21,
         "open", None, 0),
    ]
    for number, client, email, amount, offset, status, reminded, fee in invoices:
        last = None
        if reminded is not None:
            last = (today - timedelta(days=reminded)).isoformat()
        conn.execute(
            "INSERT INTO invoices (number, client, email, amount, due_date,"
            " status, last_reminded, late_fee_in_contract)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (number, client, email, amount,
             (today + timedelta(days=offset)).isoformat(),
             status, last, fee))
    carts = [
        # token, customer, email, item, total, stock, hours ago, sent, status
        ("c8f2a1", "Sarah Nasser", "sarah@example.com",
         "Stoneware dinner set, sand", 148.00, 14, 11, 0, "abandoned"),
        ("b71d09", "Omar Haddad", "omar@example.com",
         "Hand-loomed rug 160x230", 420.00, 2, 90, 2, "abandoned"),
        ("e04c55", "Nour El Din", "nour@example.com",
         "Linen throw, oat", 64.00, 3, 40, 1, "abandoned"),
        ("9aa310", "Paul Mercer", "paul@example.com",
         "Walnut serving board", 58.00, 0, 30, 0, "abandoned"),
        ("f6b812", "Dina Khalil", "dina@example.com",
         "Brass table lamp", 210.00, 6, 26, 1, "recovered"),
    ]
    conn.executemany(
        "INSERT INTO carts (token, customer, email, item, total, stock_left,"
        " abandoned_hours_ago, messages_sent, status)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", carts)
    wholesale = [
        ("Harbour Hotels Group", 38.00,
         "Over the last two years we have fitted out three of your "
         "lobbies and kept every delivery on schedule.",
         "a named contact for rush orders and first look at new "
         "seasonal pieces before they go public."),
        ("Casa Living Stores", 34.50,
         "Your two shops have carried our stoneware for eighteen "
         "months and it is now your best-selling tableware line.",
         "staff training cards for every new collection and priority "
         "restock in the busy season."),
    ]
    conn.executemany(
        "INSERT INTO wholesale (client, rate, value_done, value_next)"
        " VALUES (?, ?, ?, ?)", wholesale)
    conn.executemany(
        "INSERT INTO settings (key, value) VALUES (?, ?)",
        [("rpo_hours", "24"), ("rto_hours", "4"),
         ("last_restore_test", "")])
    conn.commit()
    return conn


def rows(conn, table):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]  # noqa: S608 - table names are ours, never user input


def invoice_dicts(conn):
    out = []
    for r in rows(conn, "invoices"):
        r["due_date"] = date.fromisoformat(r["due_date"])
        r["last_reminded"] = (date.fromisoformat(r["last_reminded"])
                              if r["last_reminded"] else None)
        r["late_fee_in_contract"] = bool(r["late_fee_in_contract"])
        out.append(r)
    return out
