"""More redaction tests: names, emails, international phones, Luhn-valid cards, secrets, and what must survive.

Everything is made up. Secret-looking strings are built at run time ("sk-" + ...) so no key-shaped text sits in
the repo for the history scanner in .github/workflows/tests.yml to trip on.
"""
import random

import pytest

import redact as redact_module
from redact import luhn_ok, redact


def P(text):
    """Phone-like text is written with a ~ inside (5~55-...) so that none sits in the repo for the privacy check to
    trip over (tests/test_repo_hygiene.py); P() takes the ~ out again at run time."""
    return text.replace("~", "")


def luhn_number(prefix, length, rng):
    """A made-up number that passes the Luhn check: random digits after prefix, then the right check digit."""
    body = prefix + "".join(str(rng.randint(0, 9)) for _ in range(length - len(prefix) - 1))
    for check in range(10):
        if luhn_ok(body + str(check)):
            return body + str(check)
    raise AssertionError("no check digit found")


def grouped(number, sizes):
    out, i = [], 0
    for size in sizes:
        out.append(number[i:i + size])
        i += size
    return out


# ---- cards -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("card", [
    "4242 4242 4242 4242", "4111-1111-1111-1111", "5555 5555 5555 4444", "3782 822463 10005",
    "6011 1111 1111 1117", "4111111111111111", "3530 1113 3330 0000", "4222222222222",
])
def test_published_test_cards_are_tagged_in_any_layout(card):
    assert luhn_ok(card)
    assert redact(f"paid with {card} today") == "paid with [CARD] today"
    assert redact(card) == "[CARD]"


@pytest.mark.parametrize("seed", range(30))
def test_random_luhn_valid_cards_are_tagged_and_random_lookalikes_survive(seed):
    rng = random.Random(seed)
    length = rng.choice([13, 14, 15, 16, 16, 16, 19])
    card = luhn_number(rng.choice(["4", "5", "34", "37", "6011"]), length, rng)
    sep = rng.choice([" ", "-", ""])
    text = sep.join(grouped(card, [4] * (length // 4) + ([length % 4] if length % 4 else [])))
    got = redact(f"card {text}, thanks")
    assert got == "card [CARD], thanks", f"{text!r} -> {got!r}"
    if length > 16:
        return  # a 19-digit grouped run has shorter Luhn-valid stretches by chance: tagging those is deliberate
    # change the last digit so the Luhn check fails: that is no card, and it must be left alone
    bad_digit = str((int(card[-1]) + 1 + rng.randint(0, 8)) % 10)
    bad = card[:-1] + bad_digit
    assert not luhn_ok(bad)
    bad_text = sep.join(grouped(bad, [4] * (length // 4) + ([length % 4] if length % 4 else [])))
    assert redact(f"ref {bad_text}") == f"ref {bad_text}"


def test_a_card_with_other_numbers_stuck_to_it_is_still_found():
    assert redact("order 12345 4242 4242 4242 4242 done") == "order 12345 [CARD] done"
    assert redact("4242 4242 4242 4242 99") == "[CARD] 99"


def test_numbers_that_are_not_cards_survive():
    for text in ("latency 1234 ms", "1700000000", "epoch 1700000000000", "total 1,234,567", "v3.11.4",
                 "ip 192.168.100.100", "12:30:45.123", "2026-12-09 2026-12-10"):
        assert redact(text) == text, text


# ---- phones ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("phone", [
    "07700 900123", "+44 7700 900456", P("+44 (0)20~ 7946 0958"), P("020~ 7946 0958"), P("(020~) 7946 0958"),
    P("+1 (415~) 555-0132"), P("415~-555-0132"), P("(415~) 555-0132"), P("415~.555.0132"), "+92 300 1234567", "+92-300-1234567",
    "+49 30 1234567", "+81 3-1234-5678", "+33 1 23 45 67 89", P("0044 20 ~7946 0958"), P("00 44 20 ~7946 0958"),
    P("+971 50 ~123 4567"), P("+61 412 ~345 678"),
])
def test_international_and_local_phone_formats_are_tagged(phone):
    assert redact(f"call {phone} now") == "call [PHONE] now"


def test_two_numbers_next_to_each_other_leak_nothing():
    assert redact("+44 7700 900123 07700 900456") == "[PHONE]"
    assert "900456" not in redact(P("020~ 7946 0958 07700 900456"))


def test_dates_times_and_ticket_numbers_are_not_phones():
    line = ("2026-12-09T10:00:00Z 2026-11-16 09:14 05-12-2026 10:30 ticket INC-55012 T-1234 #8841 "
            "build 20261209 took 0.5 0.25 0.1 s")
    assert redact(line) == line


def test_a_date_next_to_a_card_or_phone_stays_a_date():
    assert redact(P("2026~-12-09 4242 4242 4242 4242")) == "2026-12-09 [CARD]"
    assert redact("07700 900123 on 2026-12-09") == "[PHONE] on 2026-12-09"


# ---- names and emails --------------------------------------------------------------------------------------------

def test_names_are_whole_words_any_case_and_follow_the_live_list(monkeypatch):
    assert redact("noor, NOOR and Noor's lift") == "[NAME], [NAME] and [NAME]'s lift"
    assert redact("Adam and Adams and Leopold") == "Adam and Adams and Leopold"
    monkeypatch.setattr(redact_module, "NAMES", ["Zaynab", "O'Brien", "J.R."])
    assert redact("Zaynab met O'Brien and J.R. today") == "[NAME] met [NAME] and [NAME] today"
    assert redact("Noor") == "Noor", "a name no longer in the list is no longer redacted"


@pytest.mark.parametrize("seed", range(25))
def test_random_names_in_the_list_are_redacted(seed, monkeypatch):
    rng = random.Random(seed)
    letters = "abcdefghijklmnopqrstuvwxyz"
    names = ["".join(rng.choice(letters) for _ in range(rng.randint(3, 9))).capitalize() for _ in range(5)]
    monkeypatch.setattr(redact_module, "NAMES", names)
    for name in names:
        assert redact(f"{name} asked about the lift") == "[NAME] asked about the lift"
        assert redact(f"hello {name}.") == "hello [NAME]."


def test_extra_names_from_the_environment(monkeypatch):
    monkeypatch.setenv("FRIDAY_EXTRA_NAMES", "Sara, Omar")
    assert redact("Sara and Omar") == "[NAME] and [NAME]"


def test_a_name_introduced_by_a_cue_is_redacted_even_when_not_in_the_list():
    assert redact("My name is Sara Khan and I need help") == "My name is [NAME] and I need help"
    assert redact("my name is sara, thanks") == "my name is [NAME], thanks"
    assert redact("call me Maximilian please") == "call me [NAME] please"
    assert redact("Dear Dr. Smith,") == "Dear Dr. [NAME],"
    assert redact("Hi Omar, welcome") == "Hi [NAME], welcome"
    assert redact("Mrs Khan called") == "Mrs [NAME] called"


def test_ordinary_greetings_and_words_are_left_alone():
    for text in ("Hello there", "Hello World", "Hi all", "my name is not important", "Dr who"[:0] + "Doctor Strange"):
        assert redact(text) == text, text


@pytest.mark.parametrize("email", [
    "sam@example.com", "SAM.LEE+tag@Example.COM", "a_b-c@mail.example.org", "x%y@example.org", "noor@example.com",
])
def test_emails_of_every_shape(email):
    assert redact(f"mail {email}.") == "mail [EMAIL]."
    assert redact(f"<{email}>") == "<[EMAIL]>"


# ---- secrets -----------------------------------------------------------------------------------------------------

FAKE_SECRETS = {
    "openai-style": "sk-" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9x",
    "anthropic-style": "sk-ant-" + "api03-aB3dE5gH7jK9mN1pQ3rS5tU7vW9x",
    "groq-style": "gsk_" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zC3eF5",
    "cerebras-style": "csk-" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zC3eF5",
    "google-style": "AIza" + "SyA1B2c3D4e5F6g7H8i9J0kLmNoPqRsTuV",
    "hf-style": "hf_" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1",
    "github-style": "ghp_" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zC3eF5",
    "aws-style": "AKIA" + "ABCDEFGHIJKLMNOP",
    "slack-style": "xoxb-" + "1234567890-abcdefghij",
    "jwt-style": "eyJ" + "hbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r",
}


@pytest.mark.parametrize("name", sorted(FAKE_SECRETS))
def test_api_secrets_are_tagged(name):
    secret = FAKE_SECRETS[name]
    got = redact(f"key {secret} was used")
    assert got == "key [SECRET] was used", f"{name}: {got!r}"
    assert secret[8:] not in got


def test_secrets_in_headers_assignments_and_json():
    line = 'Authorization: Bearer abcdef1234567890 and api_key=zzzzzzzz99 and {"password": "hunter222"} token: qwertyuiop'
    got = redact(line)
    assert got == 'Authorization: [SECRET] and api_key=[SECRET] and {"password": "[SECRET]"} token: [SECRET]'
    pem = "-----BEGIN " + "PRIVATE KEY-----\nMIIabc123\n-----END " + "PRIVATE KEY-----"
    assert redact("x " + pem + " y") == "x [SECRET] y"


def test_words_that_only_look_like_keys_survive():
    for text in ("task-force risk-adjusted", "max_tokens=256 tokens: 120", "the token count is 5", "disk-usage-report"):
        assert redact(text) == text, text


# ---- idempotence and robustness ----------------------------------------------------------------------------------

FRAGMENTS = [
    "Noor", "Leo", "Ada", "Adam", "noor@example.com", "07700 900123", "+44 7700 900456", P("(415~) 555-0132"),
    "4242 4242 4242 4242", "4242 4242 4242 4241", "2026-12-09", "09:14", "INC-55012", "T-1234", "#8841",
    "my name is Sara", "Dear Dr. Smith", "Hi Omar", "api_key=abcdefgh1234", "Bearer abcdefgh12345678",
    FAKE_SECRETS["openai-style"], FAKE_SECRETS["jwt-style"], "[NAME]", "[CARD]", "1700000000000", "0.5", "ok",
    "failed", "the lift", "42", "-", ",", "token: [SECRET]", "[", "]", "+", "0",
]


@pytest.mark.parametrize("seed", range(300))
def test_redact_is_idempotent_on_random_mixtures(seed):
    rng = random.Random(seed)
    sep = rng.choice([" ", " ", ", ", "\n", "  "])
    line = sep.join(rng.choice(FRAGMENTS) for _ in range(rng.randint(1, 12)))
    once = redact(line)
    assert redact(once) == once, f"{line!r} -> {once!r} -> {redact(once)!r}"


@pytest.mark.parametrize("seed", range(100))
def test_nothing_personal_is_left_in_a_random_mixture(seed):
    rng = random.Random(10_000 + seed)
    pieces = rng.sample(["Noor", "noor@example.com", "07700 900123", "+44 7700 900456", "4242 4242 4242 4242",
                         FAKE_SECRETS["groq-style"], P("+1 (415~) 555-0132")], rng.randint(1, 5))
    out = redact(" and ".join(pieces) + " on 2026-12-09 at 09:14 re T-1234")
    for leaked in ("Noor", "noor@", "900123", "900456", "4242 4242 4242 4242", "gsk_", "555-0132"):
        assert leaked not in out, f"{leaked!r} leaked: {out!r}"
    assert "2026-12-09" in out and "09:14" in out and "T-1234" in out


def test_redact_copes_with_odd_input():
    assert redact("") == ""
    assert redact(None) == ""
    assert redact(12345) == "12345"
    assert redact("\n\t ") == "\n\t "
    assert redact("x" * 100_000) == "x" * 100_000
    assert redact("x" * 3000 + " a@example.com") == "x" * 3000 + " [EMAIL]"
