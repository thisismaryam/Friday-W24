"""What the repo must never hold, checked on every tracked file: real-looking personal data and API keys.

Mirrors what the starter's README says its privacy check allows (emails at example.com, phone numbers from
07700 900000 to 07700 900999, published test cards), and the key patterns in .github/workflows/tests.yml.
It also checks the docs agree with the code: the numbers in OPS.md are the constants in alerts.py, and every
command the RUNBOOK tells you to type exists.
"""
import os
import re
import subprocess

import pytest

import alerts
from redact import luhn_ok

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT = (".py", ".md", ".txt", ".yml", ".yaml", ".json", ".jsonl", ".log", ".html", ".svg", ".example", ".cfg", ".toml", "")
PUBLISHED_TEST_CARDS = {"4242424242424242", "4111111111111111", "5555555555554444", "378282246310005", "6011111111111117",
                        "3530111333300000", "4222222222222", "5105105105105100", "4012888888881881"}


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    files = [f for f in out if f and os.path.exists(os.path.join(ROOT, f))]
    return [f for f in files if f.endswith(TEXT) and not f.startswith(".git/")]


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8", errors="replace") as f:
        return f.read()


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w.-])(?:\+\d{1,3}[ -]?)?(?:\(?\d{2,4}\)?[ .-]){1,3}\d{3,4}(?![\w-])")


def test_no_real_looking_email_in_any_tracked_file():
    bad = []
    for f in tracked_files():
        for m in EMAIL.finditer(read(f)):
            if not re.search(r"@(?:[\w-]+\.)*example\.(?:com|org|net)$", m.group(0), re.I) and not m.group(0).endswith("@users.noreply.github.com"):
                bad.append((f, m.group(0)))
    assert not bad, bad[:10]


def test_no_phone_number_outside_the_drama_range():
    bad = []
    for f in tracked_files():
        if f.endswith((".jsonl", ".log", ".html", ".svg")) or f.startswith("evidence/"):
            continue
        for m in PHONE.finditer(read(f)):
            digits = re.sub(r"\D", "", m.group(0))
            if len(digits) < 9 or len(digits) > 14:
                continue
            if re.fullmatch(r"(?:44|0)?7700900\d{3}", digits):
                continue
            if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", m.group(0)) or re.search(r"\d{2}-\d{2}-\d{4}", m.group(0)) \
                    or re.fullmatch(r"(?:\d{4} ?)+", m.group(0)):
                continue    # an IP address, a date, a piece of a card number
            if re.fullmatch(r"\d{4}\d{2}\d{2}", digits) or re.fullmatch(r"20\d{6}\d*", digits):
                continue    # dates and times
            bad.append((f, m.group(0)))
    assert not bad, bad[:10]


def test_no_card_number_except_the_published_test_cards():
    bad = []
    for f in tracked_files():
        for m in re.finditer(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)", read(f)):
            digits = re.sub(r"\D", "", m.group(0))
            if luhn_ok(digits) and digits not in PUBLISHED_TEST_CARDS and not (digits.startswith("1") and len(digits) == 13):
                bad.append((f, m.group(0)))
    assert not bad, bad[:10]


def test_no_api_key_shaped_text_in_any_tracked_file():
    """The pattern the tests workflow greps the whole history for, applied to the files now."""
    yml = read(".github/workflows/tests.yml")
    pattern = re.search(r"pattern='([^']+)'", yml).group(1)
    regex = re.compile(pattern)
    bad = [f for f in tracked_files() if f != ".github/workflows/tests.yml" and regex.search(read(f))]
    assert not bad, bad


def test_env_is_not_tracked_and_is_ignored():
    files = tracked_files()
    assert ".env" not in files and not any(f.endswith("/.env") for f in files)
    ignore = read(".gitignore")
    assert re.search(r"^\.env$", ignore, re.M) and re.search(r"^data/$", ignore, re.M)
    assert ".env.example" in files
    assert re.search(r"^GROQ_API_KEY=\s*(#.*)?$", read(".env.example"), re.M), "the example file must hold no key"


# ---- the docs agree with the code ------------------------------------------------------------------------------

def test_ops_md_states_the_numbers_in_alerts_py():
    ops = read("OPS.md")
    for needle in (f"{alerts.PAGE_1H:g}", f"{alerts.PAGE_6H:g}", f"{alerts.TICKET_3D:g}", "99%", "7 days", "30 days",
                   f"**{alerts.STREAK_HOURS} hours in a row**", f"**{alerts.STREAK_BURN} or more**", f"at least\n   {alerts.STREAK_MIN_ROWS} questions",
                   "100.8 minutes"):
        assert needle in ops, needle
    assert alerts.SLO == 0.99


def test_every_command_the_runbook_names_exists():
    from friday import ops as ops_module
    runbook = read("RUNBOOK.md")
    for sub in re.findall(r"python -m friday\.ops (\w+)", runbook):
        assert sub in ("status", "switch", "probe", "fault", "check", "retention"), sub
    assert "friday.ops switch backup" in runbook and "friday.ops probe" in runbook and callable(ops_module.probe)
    for module in re.findall(r"python -m (friday\.\w+)", runbook):
        __import__(module)


def test_the_required_files_exist():
    for f in ("alerts.py", "redact.py", "OPS.md", "RUNBOOK.md", "WRITEUP.md", "ALERTS.md", "postmortems/practice.md",
              "docs/ops.svg", ".github/workflows/tests.yml", "requirements.txt", ".env.example", "README.md"):
        assert os.path.exists(os.path.join(ROOT, f)), f
    assert "```mermaid" in read("WRITEUP.md") and "docs/ops.svg" in read("WRITEUP.md")
    for f in ("OPS.md", "RUNBOOK.md", "postmortems/practice.md"):
        assert not re.search(r"^\[[^\]]*\]$", read(f), re.M), f"{f} still has an unfilled [bracket] line from the outline"
