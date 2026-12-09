"""FRIDAY's redaction tests. Run them from the folder that holds redact.py:

    python -m pytest

Every value here is made up, and only of the kinds the privacy check allows: emails at example.com,
phone numbers from the 07700 900000 to 07700 900999 drama range, and published test card numbers.
They fail until you fill in the TODOs in redact.py, and each message names the TODO to look at.
"""
from redact import luhn_ok, redact


def test_luhn_tells_real_card_numbers_from_lookalikes():
    assert luhn_ok("4242 4242 4242 4242") is True, "TODO 1 in redact.py: 4242 4242 4242 4242 is a published test card and passes the Luhn check."
    assert luhn_ok("4111-1111-1111-1111") is True, "TODO 1: dashes are fine, only the digits count. 4111-1111-1111-1111 passes."
    assert luhn_ok("4242 4242 4242 4241") is False, "TODO 1: change the last digit and the Luhn check fails."
    assert luhn_ok("0000") is False, "TODO 1: fewer than 13 digits is never a card number."


def test_emails_become_a_tag():
    got = redact("reply to sam@example.com today")
    assert got == "reply to [EMAIL] today", f"TODO 2 in redact.py: the email should become [EMAIL], but got {got!r}."


def test_real_card_numbers_become_a_tag_and_lookalikes_survive():
    got = redact("paid with 4242 4242 4242 4242, ref 4242 4242 4242 4241")
    assert "[CARD]" in got and "4242 4242 4242 4242" not in got, f"TODO 3 in redact.py: the real card number should become [CARD], but got {got!r}."
    assert "4242 4242 4242 4241" in got, f"TODO 3: a number that fails the Luhn check is not a card: keep it, but got {got!r}."


def test_phone_numbers_become_a_tag():
    got = redact("call 07700 900123 or +44 7700 900456")
    assert got == "call [PHONE] or [PHONE]", f"TODO 4 in redact.py: both phone numbers should become [PHONE], but got {got!r}."


def test_names_become_a_tag_as_whole_words():
    got = redact("Noor asked if Leo needs a lift")
    assert got == "[NAME] asked if [NAME] needs a lift", f"TODO 5 in redact.py: names in NAMES should become [NAME], but got {got!r}."
    got = redact("Adam asked")
    assert got == "Adam asked", f"TODO 5: whole words only, so Adam is not Ada: got {got!r}."


def test_times_dates_and_ticket_numbers_survive():
    line = "2026-11-16 09:14 Noor opened ticket T-1234, see INC-55012 and #8841"
    got = redact(line)
    assert "[NAME]" in got, f"TODO 5 in redact.py: Noor should become [NAME], but got {got!r}."
    for keep in ("2026-11-16", "09:14", "T-1234", "INC-55012", "#8841"):
        assert keep in got, f"{keep} is not personal data and must survive redaction, but got {got!r}."


def test_running_it_twice_changes_nothing():
    once = redact("Leo, leo@example.org, 07700 900789, card 4111 1111 1111 1111")
    assert once.count("[") == 4, f"TODO 2 to 5 in redact.py: the name, email, phone and card should all be tags, but got {once!r}."
    assert redact(once) == once, f"A second pass must not change a cleaned line, but it went from {once!r} to {redact(once)!r}."
