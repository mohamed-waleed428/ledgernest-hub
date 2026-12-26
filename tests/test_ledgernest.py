import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import logic  # noqa: E402
import store  # noqa: E402

TODAY = date(2026, 12, 26)


def invoice(days_late, status="open", reminded=None, fee=False):
    return {
        "number": "INV-1", "client": "Kwame Mensah",
        "email": "kwame@example.com", "amount": 960.0,
        "due_date": TODAY - timedelta(days=days_late),
        "status": status,
        "last_reminded": (TODAY - timedelta(days=reminded)
                          if reminded is not None else None),
        "late_fee_in_contract": fee,
    }


def cart(hours=11, sent=0, stock=14, total=148.0, status="abandoned"):
    return {"token": "abc", "customer": "Sarah Nasser", "item": "Dinner set",
            "total": total, "stock_left": stock,
            "abandoned_hours_ago": hours, "messages_sent": sent,
            "status": status}


# --- invoice reminders -------------------------------------------------
def test_stage_ladder():
    assert logic.reminder_stage(-4) is None
    assert logic.reminder_stage(-3) == "heads_up"
    assert logic.reminder_stage(1) == "gentle"
    assert logic.reminder_stage(7) == "firm"
    assert logic.reminder_stage(21) == "final"
    assert logic.reminder_stage(60) == "final"  # most serious wins


def test_paid_invoice_never_reminded():
    assert not logic.due_for_reminder(invoice(30, status="paid"), TODAY)


def test_dont_nag_inside_three_days():
    assert not logic.due_for_reminder(invoice(12, reminded=1), TODAY)
    assert logic.due_for_reminder(invoice(12, reminded=3), TODAY)


def test_not_due_yet_is_quiet():
    assert not logic.due_for_reminder(invoice(-21), TODAY)


def test_final_notice_has_pay_by_and_plan():
    subject, body = logic.reminder_text(invoice(25), "final", TODAY)
    assert "Final notice" in subject
    assert "02 Jan 2027" in body          # today + 7 days
    assert "payment plan" in body
    assert "$960.00" in body              # real amount from the data


def test_late_fee_only_when_contract_says_so():
    _, without = logic.reminder_text(invoice(25, fee=False), "final", TODAY)
    _, with_fee = logic.reminder_text(invoice(25, fee=True), "final", TODAY)
    assert "late fee" not in without
    assert "late fee" in with_fee


def test_money_report_counts_nagged_client_too():
    invoices = [invoice(25), invoice(12, reminded=1), invoice(-2),
                invoice(15, status="paid")]
    report = logic.money_report(invoices, TODAY)
    assert report["overdue_count"] == 2
    assert report["overdue_total"] == 1920.0
    assert report["due_soon_count"] == 1


# --- abandoned carts ---------------------------------------------------
def test_first_cart_nudge_at_ten_hours():
    assert logic.cart_next_message(cart(hours=9), 9) is None
    assert logic.cart_next_message(cart(hours=11), 11) == 1


def test_cart_sequence_caps_at_three():
    assert logic.cart_next_message(cart(hours=200, sent=3), 200) is None


def test_no_reminder_for_out_of_stock_or_bought():
    assert logic.cart_next_message(cart(stock=0), 50) is None
    assert logic.cart_next_message(cart(status="recovered"), 50) is None


def test_discount_only_on_last_message():
    _, first = logic.cart_message_text(cart(), 1)
    _, last = logic.cart_message_text(cart(), 3)
    assert "% off" not in first and "FREESHIP" not in first
    assert "FREESHIP" in last


def test_high_value_cart_gets_percent_offer_and_segment():
    big = cart(total=420.0, stock=2)
    assert logic.cart_segment(big) == "high"
    _, last = logic.cart_message_text(big, 3)
    assert "COMEBACK10" in last
    assert "2 left in stock" in last       # honest urgency, real stock


# --- rate rise ---------------------------------------------------------
def test_rate_notice_needs_thirty_days():
    try:
        logic.rate_notice("Casa Living", 34.5, 39.0,
                          TODAY + timedelta(days=10), TODAY, "done", "next")
        assert False, "short notice should be refused"
    except ValueError:
        pass


def test_rate_notice_clear_figures_and_old_rate_protection():
    letter = logic.rate_notice(
        "Casa Living Stores", 34.5, 39.0, TODAY + timedelta(days=60),
        TODAY, "Your shops carry our stoneware.", "priority restock.")
    assert "$34.50 to $39.00" in letter
    assert "24 February 2027" in letter
    assert "stays at the current rate" in letter


# --- backups -----------------------------------------------------------
def copies():
    return [{"media": "ssd", "offsite": False, "immutable": False},
            {"media": "hdd", "offsite": False, "immutable": False},
            {"media": "cloud", "offsite": True, "immutable": True}]


def test_healthy_321_passes():
    assert logic.backup_health(copies(), TODAY - timedelta(days=5),
                               TODAY) == []


def test_untested_backup_fails():
    problems = logic.backup_health(copies(), None, TODAY)
    assert any("never been tested" in p for p in problems)


def test_same_media_and_no_offsite_fail():
    bad = [{"media": "ssd", "offsite": False, "immutable": False}] * 3
    problems = logic.backup_health(bad, TODAY, TODAY)
    assert len(problems) == 3


# --- storage / security ------------------------------------------------
def test_seed_and_parameterized_lookup(tmp_path=None):
    path = os.path.join(os.path.dirname(__file__), "test.db")
    if os.path.exists(path):
        os.remove(path)
    conn = store.init_db(path)
    assert len(store.invoice_dicts(conn)) == 7
    # Classic injection text is treated as a literal name, finds nobody.
    row = conn.execute("SELECT * FROM carts WHERE token = ?",
                       ("' OR 1=1 --",)).fetchone()
    assert row is None
    conn.close()
    os.remove(path)


def test_owner_password():
    assert store.check_password("ledgernest")
    assert not store.check_password("wrong")
