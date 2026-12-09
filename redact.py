r"""FRIDAY's log cleaner: runs on every line before it is written, so personal data never reaches a store.

Run the tests:   python -m pytest      (on a Mac or Linux: python3 -m pytest)

Fill in the TODOs, one at a time, and run the tests after each one: a red test names the TODO it is waiting for.
Deck 5 of week 24 (Logs that leak) teaches redaction, the tags and the Luhn check, and its lab, Leaky logs,
practises them. The patterns are written for you. Season 2 taught the basics of regular expressions (week 6,
deck 3: \d, {n}, [A-Z], fullmatch and findall); the new pieces here are explained where they are used: \b (a word
edge), re.escape (takes a name literally), lookbehind (below) and sub with a function (TODO 3).
"""
import os
import re

# The first names FRIDAY's users go by. These are made up, like the course's; keep real people's details out of
# Git. The checker reads this list, so keep it a plain list of names here.
NAMES = ["Noor", "Leo", "Ada"]

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")            # 13 to 19 digits, spaces or dashes allowed
PHONE = re.compile(r"(?<![\w-])(?:\+|0)[\d ]{8,14}\d\b")   # starts with + or 0. (?<![\w-]) is a lookbehind:
#                                                            only where the character before is not a letter,
#                                                            digit or dash, so dates like 2026-05-03 are safe


def luhn_ok(number):
    """True when the digits in number pass the Luhn check and there are at least 13 of them."""
    digits = [int(c) for c in number if c.isdigit()]
    # TODO 1 (deck 5, reel "keepless": double-check each match; the lab Leaky logs has the same digit sum, but here
    #   there is one more rule, so the lab's luhn_ok alone fails a test):
    #   go through the digits from the right. Keep the 1st, 3rd, 5th... as they are; double the 2nd, 4th,
    #   6th..., and take 9 away from any doubled digit over 9. Add them all up. A real card number's total
    #   ends in 0 (total % 10 == 0). Fewer than 13 digits is never a card: return False.
    #   Hint: digits[::-1] is the list backwards, and enumerate() numbers each one from 0.
    if len(digits) < 13:
        return False
    total = 0
    for i, d in enumerate(digits[::-1]):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# ---- everything below goes beyond the starter's patterns; OPS.md ("Redaction") explains each choice ------------

# Names beyond NAMES: set FRIDAY_EXTRA_NAMES="Sara,Omar" in .env (never commit real people's names). NAMES itself is
# read on every call, so changing the list at runtime takes effect at once.
def _names():
    extra = [n.strip() for n in os.environ.get("FRIDAY_EXTRA_NAMES", "").split(",") if n.strip()]
    return sorted({n for n in [*NAMES, *extra] if n}, key=lambda n: (-len(n), n))


_NAME_CACHE = {}


def _name_pattern():
    names = tuple(_names())
    if not names:
        return None
    if names not in _NAME_CACHE:
        # Same idea as the starter's \b{name}\b, but with look-arounds so a name with a dot or apostrophe still
        # has edges, and so the inside of a tag such as [NAME] is never touched (that keeps redact idempotent).
        alt = "|".join(re.escape(n) for n in names)
        _NAME_CACHE[names] = re.compile(rf"(?<![\w\[])(?:{alt})(?![\w\]])", re.IGNORECASE)
    return _NAME_CACHE[names]


# Names nobody listed: a name that someone introduces themselves with. A list can never know every name, so this
# catches the common way a name enters a question; the rest is covered by not storing the question at all.
_WORD = r"[^\W\d_][\w'\u2019-]*"
_CAP = r"[A-Z\u00C0-\u00DE][a-z\u00DF-\u00FF'\u2019-]+"
_STOP = {"there", "all", "everyone", "everybody", "team", "world", "friday", "support", "sir", "madam", "again",
         "and", "to", "the", "a", "an", "is", "not", "just", "so", "very", "here", "back", "fine", "sorry", "good"}
_TITLE = r"(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.?\s+"
# "my name is sara" (any case, one word, plus a second word only when it starts with a capital) ...
_STRONG_CUE = re.compile(rf"(?i:\b(?:my name is|my name's|call me|i am called|i'm called)\s+)({_WORD}(?:[ ]{_CAP})?)")
# ... and a capitalised name after a greeting or a title: "Dear Dr. Smith", "Hi Omar", "Mrs Khan".
_NOT_TITLE = r"(?!(?:Mr|Mrs|Ms|Miss|Dr|Prof)\b)"
_WEAK_CUE = re.compile(rf"\b(?:(?:Dear|Hi|Hello|Hey)\s+(?:{_TITLE})?|{_TITLE})({_NOT_TITLE}{_CAP}(?:[ ]{_CAP})?)")


def _cue_name(m):
    if m.group(1).split()[0].lower() in _STOP:
        return m.group(0)
    return m.group(0)[: m.start(1) - m.start()] + "[NAME]"


# API secrets: well-known key shapes, bearer tokens and "key = value" assignments. Tag: [SECRET].
_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"(?<![A-Za-z0-9_])sk-(?:ant-|proj-|or-v1-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?<![A-Za-z0-9_])(?:csk-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}"
               r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|tgp_v1_[A-Za-z0-9_-]{20,}"
               r"|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,})"),
    re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"),   # a JWT
    re.compile(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
]
_SECRET_ASSIGN = re.compile(
    r"""(?i)\b((?:api[_-]?key|apikey|secret(?:[_-]?key)?|access[_-]?token|auth[_-]?token|token|password|passwd|pwd"""
    r"""|authorization|client[_-]?secret)["']?\s*[:=]\s*["']?)(?:(?:Bearer|Basic)\s+)?[^\s"',;]{6,}""")

_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")                  # 2026-05-03: never part of a number
_DIGIT_RUN = re.compile(r"(?<!\d)\d+(?:[ -]\d+)*(?!\d)")                 # digits, single spaces or dashes between
# Phone numbers the starter's PHONE misses: a + number with brackets, dots or dashes, and the US 415-555-0132 shape.
_PHONE_PLUS = re.compile(r"(?<![\w+.-])\+\d(?:[ ().-]{0,2}\d){7,}(?![\w])")
_PHONE_ZERO = re.compile(r"(?<![\w+.-])\(?0(?:[ ()-]{0,2}\d){7,}(?![\w])")
_PHONE_NANP = re.compile(r"(?<![\w+.-])\(?[2-9]\d{2}\)?[ .-]\d{3}[ .-]\d{4}(?![\w-])")
_DATE_START = re.compile(r"^\(?(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})")


def _digits(text):
    return sum(c.isdigit() for c in text)


def _looks_like_epoch_ms(token):
    return len(token) == 13 and token.isdigit() and token[0] == "1"   # 1700000000000: a time, not a card


def _cards_in_run(run):
    """[CARD] for every Luhn-valid stretch of 13 to 19 digits in a run of digits, even with other numbers stuck
    to it ("order 12345 4242 4242 4242 4242"). Everything else is put back as it was."""
    tokens = list(re.finditer(r"\d+", run))
    out, pos, i = [], 0, 0
    while i < len(tokens):
        hit = None
        for j in range(len(tokens) - 1, i - 1, -1):   # longest stretch first
            span = run[tokens[i].start():tokens[j].end()]
            if 13 <= _digits(span) <= 19 and luhn_ok(span) and not _looks_like_epoch_ms(span):
                hit = j
                break
        if hit is None:
            i += 1
            continue
        out.append(run[pos:tokens[i].start()])
        out.append("[CARD]")
        pos = tokens[hit].end()
        i = hit + 1
    out.append(run[pos:])
    return "".join(out)


_CARD_SHAPE = re.compile(r"\d{4}(?:[ -]\d{4}){3,4}|\d{4} \d{6} \d{5}")   # 4-4-4-4 or the Amex 4-6-5


def _phone_ok(match):
    text = match.group(0)
    n = _digits(text)
    if _DATE_START.match(text.lstrip("(")):
        return False
    if text.startswith("+") or text.lstrip("(").startswith("00"):
        return n >= 9               # too long means two numbers ran together: tag all of it, never leak half
    if n >= 13:
        return not _CARD_SHAPE.fullmatch(text)   # a card-shaped run that failed Luhn is a lookalike: keep it
    return n >= 9


def _phone(m):
    return "[PHONE]" if _phone_ok(m) else m.group(0)


def _starter_phone(m):
    # The starter's PHONE, kept as the last net. A 13+ digit run with no + is a card lookalike, not a phone.
    text = m.group(0)
    return m.group(0) if (_digits(text) >= 13 and not text.startswith("+") and not text.startswith("00")) else "[PHONE]"


def _clean_numbers(segment):
    if CARD.search(segment):
        segment = _DIGIT_RUN.sub(lambda m: _cards_in_run(m.group(0)), segment)
    # A card-shaped run that failed the Luhn check is a lookalike (OPS.md): hide it from the phone patterns.
    kept = []

    def hide(m):
        if _CARD_SHAPE.fullmatch(m.group(0)):
            kept.append(m.group(0))
            return f"\x01{len(kept) - 1}\x02"
        return m.group(0)

    segment = _DIGIT_RUN.sub(hide, segment)
    for pattern in (_PHONE_PLUS, _PHONE_ZERO, _PHONE_NANP):
        segment = pattern.sub(_phone, segment)
    segment = PHONE.sub(_starter_phone, segment)
    return re.sub("\x01(\\d+)\x02", lambda m: kept[int(m.group(1))], segment)


def redact(line):
    """Returns line with every email, real card number, phone number and name swapped for its tag:
    [EMAIL], [CARD], [PHONE], [NAME]. Times, dates and ticket numbers stay as they were.
    API secrets become [SECRET]. Running it twice gives the same line as running it once."""
    if line is None:
        return ""
    if not isinstance(line, str):
        line = str(line)
    # Secrets first: a key can contain digits and letters that other patterns would half-eat.
    for pattern in _SECRET_PATTERNS:
        line = pattern.sub("[SECRET]", line)
    line = _SECRET_ASSIGN.sub(lambda m: m.group(1) + "[SECRET]", line)
    # TODO 2 (deck 5, fill card "clean-line"): swap every EMAIL match for [EMAIL]: line = EMAIL.sub("[EMAIL]", line)
    if "@" in line:  # EMAIL is slow on a very long run of letters with no @; stored lines are capped anyway
        line = EMAIL.sub("[EMAIL]", line)
    # TODO 3 (deck 5, spot card "sub-function"): swap a CARD match for [CARD] only when luhn_ok(match) is True,
    #   and put every other match back as it was. (_cards_in_run does that, and also finds a card with other
    #   digits stuck to it.)
    # TODO 4 (deck 5): swap every PHONE match for [PHONE]. Do the cards first: a card number never starts
    #   with + or 0, so the two patterns don't fight. (Dates such as 2026-05-03 are set aside first, so a
    #   run of date digits can never be taken for a card or a phone.)
    parts = _DATE.split(line)
    dates = _DATE.findall(line)
    cleaned = [_clean_numbers(part) for part in parts]
    line = cleaned[0] + "".join(d + c for d, c in zip(dates, cleaned[1:]))
    # TODO 5 (deck 5, and Season 2's regex lesson): swap each name in NAMES for [NAME], whole words only,
    #   so Adam stays Adam. (Case does not matter: noor is Noor.)
    pattern = _name_pattern()
    if pattern:
        line = pattern.sub("[NAME]", line)
    line = _STRONG_CUE.sub(_cue_name, line)
    line = _WEAK_CUE.sub(_cue_name, line)
    return line
