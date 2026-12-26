"""Pure rules for LedgerNest. No database, no web code in here,
so every rule can be tested on its own."""

from datetime import date, timedelta

REMIND_EVERY_DAYS = 3          # never nag the same client more often
FINAL_DEADLINE_DAYS = 7        # pay-by window in the final notice
CART_FIRST_NUDGE_HOURS = 10    # first cart reminder, interest still warm
CART_MAX_MESSAGES = 3
HIGH_VALUE_CART = 300          # dollars; above this a human writes instead


def reminder_stage(days_late):
    """Which reminder an unpaid invoice gets today, or None.

    Order matters: the most serious stage wins, so a very late
    invoice only ever gets the final notice, not all four.
    """
    if days_late >= 21:
        return "final"
    if days_late >= 7:
        return "firm"
    if days_late >= 1:
        return "gentle"
    if days_late >= -3:
        return "heads_up"
    return None


def due_for_reminder(invoice, today):
    """True when this invoice should get a reminder today.

    Paid invoices never get one. Anyone reminded inside the last
    REMIND_EVERY_DAYS is skipped, even if the money is still owed;
    they still count in the money report, we just don't nag.
    """
    if invoice["status"] == "paid":
        return False
    last = invoice.get("last_reminded")
    if last and (today - last).days < REMIND_EVERY_DAYS:
        return False
    days_late = (today - invoice["due_date"]).days
    return reminder_stage(days_late) is not None


def reminder_text(invoice, stage, today, shop_name="Marrow & Finch"):
    """Build one reminder from the real invoice row.

    Amounts and dates always come from the data, never from a guess.
    The late-fee line only appears when the contract actually has one.
    """
    first = invoice["client"].split()[0]
    amount = f"${invoice['amount']:,.2f}"
    due = invoice["due_date"].strftime("%d %b %Y")
    pay_link = f"https://pay.marrowandfinch.example/{invoice['number']}"
    if stage == "heads_up":
        subject = f"Invoice {invoice['number']} is due on {due}"
        body = (f"Hi {first}, quick heads-up that invoice "
                f"{invoice['number']} for {amount} is due on {due}. "
                f"You can pay here whenever it suits you: {pay_link}")
    elif stage == "gentle":
        subject = f"Invoice {invoice['number']} - just checking in"
        body = (f"Hi {first}, invoice {invoice['number']} for {amount} "
                f"was due on {due}. It probably slipped through the "
                f"cracks, it happens. Payment link: {pay_link}")
    elif stage == "firm":
        subject = f"Invoice {invoice['number']} is now overdue"
        body = (f"Hi {first}, invoice {invoice['number']} for {amount} "
                f"was due on {due} and is still open. Could you let me "
                f"know when I can expect payment? Link: {pay_link}")
    else:  # final
        pay_by = (today + timedelta(days=FINAL_DEADLINE_DAYS)).strftime("%d %b %Y")
        fee = ""
        if invoice.get("late_fee_in_contract"):
            fee = (" As set out in our agreement, a late fee applies "
                   "from the original due date.")
        subject = f"Final notice: invoice {invoice['number']}"
        body = (f"Hi {first}, invoice {invoice['number']} for {amount} "
                f"was due on {due}. Please pay by {pay_by}: {pay_link}."
                f"{fee} If paying in one go is hard right now, reply and "
                f"we will agree a short payment plan instead.")
    return subject, body + f"\n\nThanks,\n{shop_name}"


def money_report(invoices, today):
    """What the owner sees each morning: owed, overdue, due soon."""
    overdue = [i for i in invoices
               if i["status"] != "paid" and i["due_date"] < today]
    due_soon = [i for i in invoices
                if i["status"] != "paid"
                and today <= i["due_date"] <= today + timedelta(days=3)]
    return {
        "overdue_count": len(overdue),
        "overdue_total": sum(i["amount"] for i in overdue),
        "due_soon_count": len(due_soon),
        "due_soon_total": sum(i["amount"] for i in due_soon),
    }


def cart_next_message(cart, hours_since_abandoned):
    """Next recovery message for an abandoned cart, or None.

    Stops for good once the customer bought, never reminds about
    something out of stock, and caps the whole sequence at three
    messages so we never train people to wait for a discount.
    """
    if cart["status"] in ("recovered", "bought_elsewhere"):
        return None
    if cart["stock_left"] <= 0:
        return None
    sent = cart["messages_sent"]
    if sent >= CART_MAX_MESSAGES:
        return None
    schedule = [CART_FIRST_NUDGE_HOURS, 34, 82]  # ~10h, next day, day 3
    if hours_since_abandoned < schedule[sent]:
        return None
    return sent + 1


def cart_message_text(cart, step):
    """Friendly first, trust second, small incentive only at the end."""
    first = cart["customer"].split()[0]
    item = cart["item"]
    link = f"https://marrowandfinch.example/cart/{cart['token']}"
    honest_stock = ""
    if 0 < cart["stock_left"] <= 3:
        honest_stock = f" There are {cart['stock_left']} left in stock."
    if step == 1:
        return (f"You left something behind",
                f"Hi {first}, you were looking at the {item} earlier. "
                f"We saved your cart for you.{honest_stock} "
                f"Pick up where you left off: {link}")
    if step == 2:
        return (f"Still thinking about the {item}?",
                f"Hi {first}, no rush. Every order can be returned "
                f"within 30 days and checkout is secure, so you can "
                f"try the {item} at home first. Your cart: {link}")
    # step 3: one small push, chosen by why people usually leave
    if cart["total"] >= HIGH_VALUE_CART:
        offer = "Use code COMEBACK10 for 10% off in the next 24 hours."
    else:
        offer = "Shipping is on us if you finish today, code FREESHIP."
    return (f"One last nudge on the {item}",
            f"Hi {first}, your {item} is still saved.{honest_stock} "
            f"{offer} Finish here: {link}")


def cart_segment(cart):
    return "high" if cart["total"] >= HIGH_VALUE_CART else "standard"


def rate_notice(client, old_rate, new_rate, effective, today,
                value_done, value_next):
    """Rate-rise letter for an existing wholesale client.

    Refuses short notice: 30 to 90 days, so nobody is caught off
    guard. Work booked before the effective date keeps the old rate.
    """
    notice_days = (effective - today).days
    if notice_days < 30:
        raise ValueError("Give at least 30 days notice before a rate rise")
    if notice_days > 90:
        raise ValueError("More than 90 days notice just gets forgotten")
    first = client.split()[0]
    return (
        f"Hi {first},\n\n"
        f"I have loved working with you. {value_done}\n\n"
        f"From here I want to add more: {value_next}\n\n"
        f"So I am writing with plenty of notice: from "
        f"{effective.strftime('%d %B %Y')} our rate moves from "
        f"${old_rate:,.2f} to ${new_rate:,.2f} per order. Anything you "
        f"book before that date stays at the current rate, so if you "
        f"have orders planned, booking them early locks the old price in.\n\n"
        f"Thanks for trusting us with your shelves.\nMarrow & Finch"
    )


def backup_health(copies, last_restore_test, today, max_test_age_days=30):
    """3-2-1 check: three copies, two media, one offsite, tested.

    A backup that was never restored is a hope, not a backup, so an
    old or missing restore test fails the whole check.
    """
    problems = []
    if len(copies) < 3:
        problems.append("Fewer than three copies")
    if len({c["media"] for c in copies}) < 2:
        problems.append("All copies on the same kind of storage")
    if not any(c["offsite"] for c in copies):
        problems.append("No copy stored offsite")
    if not any(c.get("immutable") for c in copies):
        problems.append("No copy out of ransomware's reach")
    if last_restore_test is None:
        problems.append("Restore has never been tested")
    elif (today - last_restore_test).days > max_test_age_days:
        problems.append("Restore test is older than "
                        f"{max_test_age_days} days")
    return problems
