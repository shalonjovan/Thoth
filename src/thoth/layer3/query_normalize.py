"""Shared, deterministic text normalization for Layer-3 question parsing.

Normalization is deliberately conservative: it expands unambiguous month and
geography abbreviations, numeric date forms, number words in parser helpers,
and common domain typos. It never changes a numeric value supplied by the
user; it only makes wording easier for the typed parser and agent prompts to
reason about.
"""
from __future__ import annotations

import re
import unicodedata

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_MONTH_NUM = {m.lower(): i + 1 for i, m in enumerate(MONTH_NAMES)}

_MONTH_ABBR = {
    "jan": "january", "feb": "february", "mar": "march", "apr": "april",
    "jun": "june", "jul": "july", "aug": "august", "sep": "september",
    "sept": "september", "oct": "october", "nov": "november", "dec": "december",
}

# Number words used only where the parser expects a count/threshold (top N,
# last N months, above N percent). Kept separate from the question text so we
# do not rewrite ordinary prose such as "one of the states".
_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_NUMBER_WORD_ALT = "|".join(sorted([*_UNITS, *_TENS, "hundred", "couple"],
                                   key=len, reverse=True))
NUMBER_TOKEN_RE = (
    rf"(?:-?\d+(?:\.\d+)?|(?:{_NUMBER_WORD_ALT})(?:[-\s]+(?:{_NUMBER_WORD_ALT}))*)"
)


def parse_number(token: str | None) -> float | None:
    """Parse digits or an English number phrase used as a count/threshold."""
    if token is None:
        return None
    s = str(token).strip().lower().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    words = [w for w in re.split(r"[\s-]+", s) if w and w != "and"]
    if "couple" in words:
        # "a couple of months" -> 2
        if len(words) == 1:
            return 2.0
        return None
    total = 0
    current = 0
    for word in words:
        if word == "hundred":
            current = (current or 1) * 100
        elif word in _UNITS:
            current += _UNITS[word]
        elif word in _TENS:
            current += _TENS[word]
        else:
            return None
    total += current
    return float(total) if words else None


def parse_int(token: str | None) -> int | None:
    val = parse_number(token)
    if val is None or val != int(val):
        return None
    return int(val)


def _damerau_levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    """Small bounded Damerau-Levenshtein distance (adjacent transposition=1)."""
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    prev2: list[int] | None = None
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i] + [0] * len(b)
        row_min = cur[0]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb
                    and prev2 is not None):
                cur[j] = min(cur[j], prev2[j - 2] + 1)
            row_min = min(row_min, cur[j])
        if row_min > max_dist:
            return max_dist + 1
        prev2, prev = prev, cur
    return prev[-1]


# Conservative domain vocabulary for typo correction. Kept intentionally
# small to avoid "correcting" ordinary words into unrelated domain terms.
_TYPO_VOCAB = sorted({
    "inflation", "inflationary", "index", "percent", "monthly",
    "combined", "rural", "urban", "countryside", "division", "divisions",
    "category", "categories", "restaurant", "restaurants", "vegetable",
    "vegetables", "pulses", "spices", "clothing", "footwear", "housing",
    "furnishings", "transport", "education", "recreation", "personal",
    "tobacco", "intoxicants", "electricity", "petrol", "diesel",
    "onion", "tomato", "potato", "cereals", "compare", "comparison",
    "trend", "trending", "highest", "lowest", "increase", "decrease",
    "january", "february", "march", "april", "june", "july", "august",
    "september", "october", "november", "december",
    # Distinctive state/UT names so small misspellings resolve to the
    # canonical geography; generic short fragments (west, uttar, tamil)
    # are deliberately excluded to avoid "correcting" ordinary words.
    "andaman", "nicobar", "arunachal", "andhra", "assam", "bihar",
    "chandigarh", "chhattisgarh", "gujarat", "haryana", "himachal",
    "jharkhand", "karnataka", "kerala", "ladakh", "lakshadweep",
    "madhya", "maharashtra", "manipur", "meghalaya", "mizoram",
    "nagaland", "odisha", "puducherry", "punjab", "rajasthan",
    "sikkim", "telangana", "tripura", "uttarakhand", "bengal",
    "jammu", "kashmir", "dadra", "haveli", "daman", "delhi",
    # Distinctive components of multi-word state names.
    "nadu", "pradesh",
})
_TYPO_SET = set(_TYPO_VOCAB)
_WORD_RE = re.compile(r"[a-z]+")


def _fix_token_typos(text: str) -> str:
    def repl(match: re.Match) -> str:
        tok = match.group(0)
        if len(tok) < 4 or tok in _TYPO_SET:
            return tok
        limit = 1 if len(tok) <= 8 else 2
        best: list[str] = []
        best_d = limit + 1
        for cand in _TYPO_VOCAB:
            if abs(len(cand) - len(tok)) > limit:
                continue
            d = _damerau_levenshtein(tok, cand, limit)
            if d < best_d:
                best, best_d = [cand], d
            elif d == best_d and d <= limit:
                best.append(cand)
        if len(best) == 1 and best_d <= limit:
            return best[0]
        return tok
    return _WORD_RE.sub(repl, text)


def _yy(year: str) -> str:
    n = int(year)
    return str(1900 + n if n >= 70 else 2000 + n)


def normalize_question(text: str) -> str:
    """Normalize punctuation, abbreviations, dates, and small typos."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = (t.replace("\u00a0", " ").replace("’", "'").replace("‘", "'")
         .replace("“", '"').replace("”", '"')
         .replace("–", "-").replace("—", "-").replace("−", "-"))
    t = re.sub(r"\s+", " ", t).strip()

    # Unambiguous named abbreviations. Dotted forms are safe regardless of
    # case; undotted uppercase forms are accepted in their conventional case
    # so ordinary words like "up" are never rewritten.
    dotted = {
        r"(?i)\bt\.\s*n\.?": "tamil nadu",
        r"(?i)\bm\.\s*p\.?": "madhya pradesh",
        r"(?i)\ba\.\s*p\.?": "andhra pradesh",
        r"(?i)\bu\.\s*p\.?": "uttar pradesh",
    }
    for pat, repl in dotted.items():
        t = re.sub(pat, repl, t)
    t = re.sub(r"(?i)\bj\s*&\s*k\b", "jammu and kashmir", t)
    upper_abbr = {
        r"\bTN\b": "tamil nadu",
        r"\bMP\b": "madhya pradesh",
        r"\bAP\b": "andhra pradesh",
        r"\bUP\b": "uttar pradesh",
        r"\bJ&K\b": "jammu and kashmir",
    }
    for pat, repl in upper_abbr.items():
        t = re.sub(pat, repl, t)
    t = t.lower()

    # Common contractions (safe, small set).
    t = re.sub(r"\b(what|how|where|when|who|it|that|there)'s\b", r"\1 is", t)
    t = re.sub(r"\b(what|how|where|when|who|they|we)'re\b", r"\1 are", t)
    t = re.sub(r"\bcpi's\b", "cpi", t)

    # Numeric dates: 09/2026 and 2026-09 -> september 2026.
    def _month_year(m: re.Match) -> str:
        return f"{MONTH_NAMES[int(m.group('month')) - 1].lower()} {m.group('year')}"

    t = re.sub(r"(?<![\d/.-])(?P<month>0?[1-9]|1[0-2])[/-](?P<year>20\d{2})(?!\d)",
               _month_year, t)
    t = re.sub(r"(?<!\d)(?P<year>20\d{2})[/-](?P<month>0?[1-9]|1[0-2])(?!\d)",
               _month_year, t)

    def _month_yy_slash(m: re.Match) -> str:
        yy = int(m.group("year"))
        if not (20 <= yy <= 39):
            return m.group(0)
        return f"{MONTH_NAMES[int(m.group('month')) - 1].lower()} {2000 + yy}"

    # Shorter numeric form: 09/26 -> september 2026 (not fractions).
    t = re.sub(
        r"(?<![\d/.-])(?P<month>0?[1-9]|1[0-2])/(?P<year>\d{2})(?!\d)",
        _month_yy_slash, t)

    # & -> and for category phrases such as "food & beverages".
    t = t.replace("&", " and ")
    t = re.sub(r"\bper[\s-]+cent\b", "percent", t)

    # Expand unambiguous month abbreviations (full names are left alone).
    def _month_abbr(m: re.Match) -> str:
        return _MONTH_ABBR.get(m.group(1), m.group(1))

    t = re.sub(r"\b(january|jan|february|feb|march|mar|april|apr|june|jun|"
               r"july|jul|august|aug|september|sept|sep|october|oct|"
               r"november|nov|december|dec)\b\.?", _month_abbr, t)

    # Two-digit years adjacent to a month: "oct '26", "oct-26", "oct 26".
    month_alt = "|".join(m.lower() for m in MONTH_NAMES)

    def _two_digit(m: re.Match) -> str:
        sep, yy = m.group(2), m.group(3)
        if not sep and not (20 <= int(yy) <= 39):
            return m.group(0)
        return f"{m.group(1)} {_yy(yy)}"

    t = re.sub(
        rf"\b({month_alt})(\s*['/-]\s*|\s+)(\d{{2}})(?!\d)",
        _two_digit, t,
    )

    t = _fix_token_typos(t)
    t = re.sub(r"\s+", " ", t).strip()
    return t
