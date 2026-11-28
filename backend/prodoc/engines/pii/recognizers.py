"""Pattern recognizers with checksum/context validation. Deterministic, offline, auditable.
NER-based types (PERSON, ORG, LOCATION) need a model provider such as Presidio — see engine.py."""

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass


def luhn(s: str) -> bool:
    d = [int(c) for c in re.sub(r"\D", "", s)]
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            n -= 9 if n > 9 else 0
        total += n
    return total % 10 == 0


_V_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
        [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
        [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_V_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
        [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff(s: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(re.sub(r"\D", "", s))):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


def iban_ok(s: str) -> bool:
    s = s.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    n = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(n) % 97 == 1


def ssn_ok(s: str) -> bool:
    a, g, n = s.split("-")
    return a not in ("000", "666") and not a.startswith("9") and g != "00" and n != "0000"


def ip_ok(s: str) -> bool:
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        return False
    return not ip.is_unspecified


def digits_between(lo: int, hi: int) -> Callable[[str], bool]:
    return lambda s: lo <= len(re.sub(r"\D", "", s)) <= hi


@dataclass(frozen=True)
class Recognizer:
    entity_type: str
    pattern: re.Pattern
    score: float
    validate: Callable[[str], bool] | None = None
    context: tuple[str, ...] = ()  # nearby words that raise confidence
    context_score: float | None = None
    requires_context: bool = False


def _r(t, p, score, validate=None, context=(), context_score=None, requires_context=False, flags=0):
    return Recognizer(t, re.compile(p, flags), score, validate, context, context_score, requires_context)


# Order = priority when matches overlap.
RECOGNIZERS: list[Recognizer] = [
    _r("CREDIT_CARD", r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)", 0.95, luhn, ("card", "visa", "mastercard", "credit", "debit")),
    _r("AADHAAR", r"(?<!\d)[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)", 0.9, verhoeff, ("aadhaar", "aadhar", "uidai", "uid")),
    _r("IBAN", r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b", 0.95, iban_ok),
    _r("PAN", r"\b[A-Z]{3}[ABCFGHLJPTK][A-Z]\d{4}[A-Z]\b", 0.85, None, ("pan", "income tax", "permanent account"), 0.95),
    _r("US_SSN", r"\b\d{3}-\d{2}-\d{4}\b", 0.85, ssn_ok, ("ssn", "social security")),
    _r("EMAIL", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b", 0.99),
    _r("IP_ADDRESS", r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b", 0.8, ip_ok),
    _r("IFSC", r"\b[A-Z]{4}0[A-Z0-9]{6}\b", 0.6, None, ("ifsc", "branch", "bank"), 0.9),
    _r("PASSPORT", r"\b[A-PR-WY][1-9]\d{6}\b", 0.4, None, ("passport",), 0.9),
    _r("BANK_ACCOUNT", r"(?<!\d)\d{9,18}(?!\d)", 0.4, None, ("account", "a/c", "acct", "acc no"), 0.85,
       requires_context=True),
    _r("PHONE", r"(?<![\w+])\+?\d[\d ().-]{7,16}\d(?!\w)", 0.6, digits_between(10, 13),
       ("phone", "tel", "mobile", "mob", "call", "contact", "fax"), 0.9),
]

CONTEXT_WINDOW = 60  # characters on either side


@dataclass
class Match:
    entity_type: str
    start: int
    end: int
    text: str
    score: float
    source: str


def find_pii(text: str, entity_types: set[str] | None = None, min_score: float = 0.5) -> list[Match]:
    lowered = text.lower()
    found: list[Match] = []
    for rec in RECOGNIZERS:
        if entity_types and rec.entity_type not in entity_types:
            continue
        for m in rec.pattern.finditer(text):
            value = m.group(0)
            if rec.validate and not rec.validate(value):
                continue
            window = lowered[max(0, m.start() - CONTEXT_WINDOW): m.end() + CONTEXT_WINDOW]
            has_ctx = any(c in window for c in rec.context)
            if rec.requires_context and not has_ctx:
                continue
            score = (rec.context_score or min(1.0, rec.score + 0.05)) if has_ctx else rec.score
            if score < min_score:
                continue
            if any(m.start() < f.end and f.start < m.end() for f in found):
                continue  # a higher-priority recognizer already claimed this span
            found.append(Match(rec.entity_type, m.start(), m.end(), value, round(score, 2), f"regex:{rec.entity_type.lower()}"))
    return sorted(found, key=lambda f: f.start)
