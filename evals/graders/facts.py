"""Find the dates, times and money amounts a text states.

Each is turned into one canonical form, so that ``Nov 25`` and
``2026-11-25``, or ``$1,200`` and ``$1200.00``, count as the same.
"""

import re

_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december")
_MONTH = (
    r"(january|february|march|april|may|june|july|august|september|"
    r"october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|"
    r"oct|nov|dec)\.?")
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_MONTH_DAY = re.compile(rf"\b{_MONTH}\s+{_DAY}\b")
_DAY_MONTH = re.compile(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}(?![a-z])")
_ISO_DATE = re.compile(r"\b\d{4}-(\d{2})-(\d{2})\b")
_SLASH_DATE = re.compile(
    r"(?<![\w/])(\d{1,2})/(\d{1,2})(?:/\d{2,4})?(?![\w/])")
_WEEKDAYS = {
    "monday": "monday", "tuesday": "tuesday", "tues": "tuesday",
    "wednesday": "wednesday", "thursday": "thursday",
    "thurs": "thursday", "friday": "friday", "saturday": "saturday",
    "sunday": "sunday",
}
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})(?:'s|s)?\b")
_CLOCK_12 = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?(?![a-z])")
_CLOCK_24 = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_RELATIVE = re.compile(
    r"\b(today|tonight|tomorrow|yesterday|noon|midnight|eod|"
    r"end of (?:the )?(?:day|week|month)|"
    r"(?:next|this|last) (?:week|month|quarter|year|weekend))\b")
_AMOUNT = r"\d[\d,]*(?:\.\d+)?"
_SCALE = r"(?:\s?(?:k|m|bn|thousand|million|billion)\b)?"
_MONEY_SIGN = re.compile(
    rf"(?:[$€£₱]\s?|\b(?:usd|php|eur|gbp)\s?)({_AMOUNT}{_SCALE})")
_MONEY_WORD = re.compile(
    rf"\b({_AMOUNT}{_SCALE})\s?(?:dollars|usd|pesos|php|euros|eur)\b")


def _date(month, day):
    """Return the canonical form of a month and day."""
    return f"date {int(month):02d}-{int(day):02d}"


def _month_number(name):
    """Return the number of a full or short month name."""
    return next(
        index for index, month in enumerate(_MONTHS, start=1)
        if month.startswith(name[:3]))


def dates_and_times(text):
    """Return the canonical dates and times in ``text``."""
    lowered = text.lower().replace("’", "'")
    found = set()
    for name, day in _MONTH_DAY.findall(lowered):
        found.add(_date(_month_number(name), day))
    for day, name in _DAY_MONTH.findall(lowered):
        found.add(_date(_month_number(name), day))
    for month, day in _ISO_DATE.findall(lowered):
        found.add(_date(month, day))
    for month, day in _SLASH_DATE.findall(lowered):
        if 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            found.add(_date(month, day))
    found.update(_WEEKDAYS[name] for name in _WEEKDAY.findall(lowered))
    spans = []
    for match in _CLOCK_12.finditer(lowered):
        hour, minute, half = match.groups()
        hour = int(hour) % 12 + (12 if half == "p" else 0)
        found.add(f"time {hour:02d}:{minute or '00'}")
        spans.append(match.span())
    for match in _CLOCK_24.finditer(lowered):
        if not any(a <= match.start() < b for a, b in spans):
            found.add(f"time {int(match[1]):02d}:{match[2]}")
    found.update(
        " ".join(phrase.replace(" the ", " ").split())
        for phrase in _RELATIVE.findall(lowered))
    return found


def money(text):
    """Return the canonical money amounts in ``text``."""
    lowered = text.lower()
    found = set()
    for pattern in (_MONEY_SIGN, _MONEY_WORD):
        for amount in pattern.findall(lowered):
            plain = amount.replace(",", "").replace(" ", "")
            found.add(re.sub(r"\.0+(?!\d)", "", plain))
    return found
