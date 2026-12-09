r"""FRIDAY's log cleaner: runs on every line before it is written, so personal data never reaches a store.

Run the tests:   python -m pytest      (on a Mac or Linux: python3 -m pytest)

Fill in the TODOs, one at a time, and run the tests after each one: a red test names the TODO it is waiting for.
Deck 5 of week 24 (Logs that leak) teaches redaction, the tags and the Luhn check, and its lab, Leaky logs,
practises them. The patterns are written for you. Season 2 taught the basics of regular expressions (week 6,
deck 3: \d, {n}, [A-Z], fullmatch and findall); the new pieces here are explained where they are used: \b (a word
edge), re.escape (takes a name literally), lookbehind (below) and sub with a function (TODO 3).
"""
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
    return False


def redact(line):
    """Returns line with every email, real card number, phone number and name swapped for its tag:
    [EMAIL], [CARD], [PHONE], [NAME]. Times, dates and ticket numbers stay as they were."""
    # TODO 2 (deck 5, fill card "clean-line"): swap every EMAIL match for [EMAIL]: line = EMAIL.sub("[EMAIL]", line)
    #
    # TODO 3 (deck 5, spot card "sub-function"): swap a CARD match for [CARD] only when luhn_ok(match) is True,
    #   and put every other match back as it was. sub can take a function: CARD.sub(lambda m: ..., line),
    #   where m.group(0) is the matched text.
    #
    # TODO 4 (deck 5): swap every PHONE match for [PHONE]. Do the cards first: a card number never starts
    #   with + or 0, so the two patterns don't fight.
    #
    # TODO 5 (deck 5, and Season 2's regex lesson): swap each name in NAMES for [NAME], whole words only,
    #   so Adam stays Adam: re.sub(rf"\b{re.escape(name)}\b", "[NAME]", line) for each name. Two pieces are new:
    #   \b means a word edge (the start or end of a word), and re.escape(name) makes the name match only itself,
    #   even if it holds a character that means something in a pattern, like a dot.
    return line
