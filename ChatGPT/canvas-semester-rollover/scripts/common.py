"""Shared helpers for canvas-semester-rollover.

Everything that detects or rewrites a date goes through this module so that
inventory, apply and validate see exactly the same occurrences in the same
order. If you change a regex here, rerun inventory before apply.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# Time zones
# ---------------------------------------------------------------------------
# Canvas stores Rails time zone names in <time_zone_edited>. The export itself
# writes datetimes in UTC without a suffix.
RAILS_TZ = {
    "Central Time (US & Canada)": "America/Chicago",
    "Eastern Time (US & Canada)": "America/New_York",
    "Mountain Time (US & Canada)": "America/Denver",
    "Pacific Time (US & Canada)": "America/Los_Angeles",
    "Arizona": "America/Phoenix",
    "Alaska": "America/Juneau",
    "Hawaii": "Pacific/Honolulu",
    "Indiana (East)": "America/Indiana/Indianapolis",
    "Atlantic Time (Canada)": "America/Halifax",
    "Newfoundland": "America/St_Johns",
    "London": "Europe/London",
    "UTC": "UTC",
}

UTC = dt.timezone.utc
ISO_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")


def parse_canvas_value(value: str):
    """Return (kind, parsed). kind is 'datetime' (UTC naive in file) or 'date'."""
    value = value.strip()
    if "T" in value:
        stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return "datetime", stamp.astimezone(UTC)
    return "date", dt.date.fromisoformat(value)


def utc_to_local(d: dt.datetime, tz: ZoneInfo) -> dt.datetime:
    return d.astimezone(tz)


def local_to_canvas_utc(day: dt.date, t: dt.time, tz: ZoneInfo) -> str:
    local = dt.datetime.combine(day, t).replace(tzinfo=tz)
    # Reject wall-clock times that do not exist (DST spring-forward gap).
    roundtrip = local.astimezone(UTC).astimezone(tz)
    if roundtrip.replace(tzinfo=None) != local.replace(tzinfo=None):
        raise ValueError(f"{day} {t} does not exist in {tz} (DST gap)")
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------------------
# Human-readable dates in free text
# ---------------------------------------------------------------------------
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                 "Saturday", "Sunday"]
DASHES = "-\u2013\u2014"

_MON = (r"(?P<mon>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
        r"June?|July?|Aug(?:ust)?|Sep(?:tember|t)?|Oct(?:ober)?|"
        r"Nov(?:ember)?|Dec(?:ember)?)\b(?P<mondot>\.)?")
_WD = (r"(?P<wd>Monday|Mon|Tuesday|Tues|Tue|Wednesday|Wed|Thursday|Thurs|"
       r"Thur|Thu|Friday|Fri|Saturday|Sat|Sunday|Sun)\b(?P<wddot>\.)?")
_WD_PREFIX = r"(?:\b" + _WD + r"(?P<wdsep>,?\s+))?"
_ORD = r"(?:st|nd|rd|th)"
_RANGE = (r"(?:(?P<rsep>\s*[" + DASHES + r"]\s*)(?P<day2>\d{1,2})(?P<ord2>" + _ORD + r")?(?!\d))?")
_YEAR = r"(?:(?P<ysep>,?\s+)(?P<year>\d{4})\b)?"

MDY_RE = re.compile(
    _WD_PREFIX + r"\b" + _MON + r"\s+(?P<day>\d{1,2})(?P<ord>" + _ORD + r")?(?!\d|:\d)"
    + _RANGE + _YEAR, re.IGNORECASE)
DMY_RE = re.compile(
    _WD_PREFIX + r"\b(?P<day>\d{1,2})(?P<ord>" + _ORD + r")?\s+(?:of\s+)?" + _MON + _YEAR,
    re.IGNORECASE)
# Numeric m/d is only trusted with a year, a weekday, or a scheduling keyword,
# otherwise fractions like 1/2 would be flagged everywhere.
NUM_RE = re.compile(
    r"(?:(?P<kw>\b(?:due|by|until|week of)\s+)|" + _WD_PREFIX[3:-2] + r")?"
    r"(?<![\d/])(?P<m>\d{1,2})/(?P<d>\d{1,2})(?:/(?P<y>\d{4}|\d{2}))?(?![\d/])",
    re.IGNORECASE)
ISO_TEXT_RE = re.compile(r"(?<![\d-])(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?![\d-])")

MONTH_LOOKUP = {m[:3].lower(): i + 1 for i, m in enumerate(MONTH_NAMES)}
WD_LOOKUP = {w[:3].lower(): i for i, w in enumerate(WEEKDAY_NAMES)}


def _case_like(src: str, text: str) -> str:
    if src.isupper() and len(src) > 1:
        return text.upper()
    if src[:1].islower():
        return text.lower()
    return text


def _ordinal(n: int) -> str:
    if 11 <= n % 100 <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


@dataclass
class DateHit:
    start: int
    end: int
    text: str
    kind: str                 # mdy | dmy | num | iso
    month: int
    day: int
    year: int | None          # as written (None if absent)
    day2: int | None = None   # range end day, same month as written
    weekday: int | None = None
    groups: dict = field(default_factory=dict)

    # ---- formatting -------------------------------------------------------
    def format(self, new: dt.date, new_end: dt.date | None = None) -> str:
        """Render `new` in the same written style as the original text."""
        g = self.groups
        if self.kind == "iso":
            return new.isoformat()
        if self.kind == "num":
            m = f"{new.month:02d}" if g["m"].startswith("0") and len(g["m"]) == 2 else str(new.month)
            dd = f"{new.day:02d}" if g["d"].startswith("0") and len(g["d"]) == 2 else str(new.day)
            out = f"{m}/{dd}"
            if g.get("y"):
                out += "/" + (str(new.year) if len(g["y"]) == 4 else f"{new.year % 100:02d}")
            return (g.get("kw") or "") + self._wd_text(new) + out
        mon_src = g["mon"]
        dotted = bool(g.get("mondot"))
        day = self._day_text(g["day"], g.get("ord"), new.day)
        rng = ""
        if self.day2 is not None:
            if new_end is None:
                raise ValueError(f"range '{self.text}' needs an end date")
            d2 = self._day_text(g["day2"], g.get("ord2"), new_end.day)
            if new_end.month != new.month:
                d2 = self._month_text(mon_src, dotted, new_end.month) + " " + d2
            rng = g["rsep"] + d2
        year = ""
        if g.get("year"):
            yr = (new_end or new).year if self.day2 is not None else new.year
            year = g["ysep"] + str(yr)
        mon = self._month_text(mon_src, dotted, new.month)
        wd = self._wd_text(new)
        if self.kind == "mdy":
            return f"{wd}{mon} {day}{rng}{year}"
        sep = " of " if re.search(r"\sof\s", self.text, re.IGNORECASE) else " "
        return f"{wd}{day}{sep}{mon}{year}"

    @staticmethod
    def _month_text(src: str, dotted: bool, month: int) -> str:
        low = src.lower()
        full = MONTH_NAMES[month - 1]
        if low == "may":
            style = "abbr" if dotted else "full"
        elif low in {n.lower() for n in MONTH_NAMES}:
            style = "full"
        else:
            style = "abbr"
        if style == "full":
            txt = full
        elif low == "sept" and month == 9:
            txt = "Sept"
        else:
            txt = full[:3]
        txt = _case_like(src, txt)
        if style == "abbr" and dotted and month != 5:
            txt += "."
        return txt

    @staticmethod
    def _day_text(src: str, ord_src: str | None, n: int) -> str:
        s = f"{n:02d}" if src.startswith("0") and len(src) == 2 else str(n)
        if ord_src:
            s += _case_like(ord_src, _ordinal(n))
        return s

    def _wd_text(self, new: dt.date) -> str:
        g = self.groups
        if not g.get("wd"):
            return ""
        src = g["wd"]
        low = src.lower()
        full = WEEKDAY_NAMES[new.weekday()]
        if low in {w.lower() for w in WEEKDAY_NAMES}:
            txt = full
        elif low in ("tues", "thur", "thurs"):
            txt = {1: "Tues", 3: "Thurs" if low == "thurs" else "Thur"}.get(new.weekday(), full[:3])
        else:
            txt = full[:3]
        return _case_like(src, txt) + (g.get("wddot") or "") + (g.get("wdsep") or "")


def _month_ok(token: str) -> bool:
    # Case-insensitive regex, but month words must start upper-case or be all caps.
    return token[:1].isupper()


def find_dates(text: str) -> list[DateHit]:
    """Find human-readable dates. Returned in text order, non-overlapping."""
    hits: list[DateHit] = []
    taken: list[tuple[int, int]] = []

    def free(s, e):
        return all(e <= a or s >= b for a, b in taken)

    for m in MDY_RE.finditer(text):
        g = m.groupdict()
        if not _month_ok(g["mon"]) or (g.get("wd") and not g["wd"][:1].isupper()):
            if not _month_ok(g["mon"]):
                continue
            # lower-case weekday: re-run without it by trimming the prefix
            g = dict(g, wd=None, wddot=None, wdsep=None)
        s, e = (m.start("mon") if not g.get("wd") else m.start()), m.end()
        day = int(g["day"])
        if not 1 <= day <= 31:
            continue
        year = int(g["year"]) if g.get("year") else None
        hits.append(DateHit(s, e, text[s:e], "mdy", MONTH_LOOKUP[g["mon"][:3].lower()], day, year,
                            int(g["day2"]) if g.get("day2") else None,
                            WD_LOOKUP[g["wd"][:3].lower()] if g.get("wd") else None,
                            {k: v for k, v in g.items()}))
        taken.append((s, e))
    for m in DMY_RE.finditer(text):
        g = m.groupdict()
        if not _month_ok(g["mon"]):
            continue
        s, e = m.start(), m.end()
        if g.get("wd") and not g["wd"][:1].isupper():
            s = m.start("day")
            g = dict(g, wd=None, wddot=None, wdsep=None)
        if not free(s, e):
            continue
        day = int(g["day"])
        if not 1 <= day <= 31:
            continue
        year = int(g["year"]) if g.get("year") else None
        hits.append(DateHit(s, e, text[s:e], "dmy", MONTH_LOOKUP[g["mon"][:3].lower()], day, year,
                            None, WD_LOOKUP[g["wd"][:3].lower()] if g.get("wd") else None, dict(g)))
        taken.append((s, e))
    for m in NUM_RE.finditer(text):
        g = m.groupdict()
        if not (g.get("y") or g.get("wd") or g.get("kw")):
            continue
        s, e = m.start(), m.end()
        if not free(s, e):
            continue
        mo, dy = int(g["m"]), int(g["d"])
        if not (1 <= mo <= 12 and 1 <= dy <= 31):
            continue
        y = g.get("y")
        year = (int(y) + 2000 if len(y) == 2 else int(y)) if y else None
        hits.append(DateHit(s, e, text[s:e], "num", mo, dy, year, None,
                            WD_LOOKUP[g["wd"][:3].lower()] if g.get("wd") else None, dict(g)))
        taken.append((s, e))
    for m in ISO_TEXT_RE.finditer(text):
        s, e = m.start(), m.end()
        if not free(s, e):
            continue
        g = m.groupdict()
        try:
            dt.date(int(g["y"]), int(g["m"]), int(g["d"]))
        except ValueError:
            continue
        hits.append(DateHit(s, e, text[s:e], "iso", int(g["m"]), int(g["d"]), int(g["y"]), groups=dict(g)))
        taken.append((s, e))
    hits.sort(key=lambda h: h.start)
    return hits


def resolve_hit(hit: DateHit, window: tuple[dt.date, dt.date], yearless_window=None):
    """Return (date, end_date, category). category in course|citation|ambiguous|invalid.

    Dates with an explicit year use `window`. Yearless dates use the tighter
    `yearless_window` (defaults to `window`): a yearless date outside it is
    'ambiguous' and must be decided by the instructor, never shifted silently.
    """
    lo, hi = window if (hit.year or yearless_window is None) else yearless_window
    years = [hit.year] if hit.year else list(range(lo.year - 1, hi.year + 2))
    found = []
    for y in years:
        try:
            d = dt.date(y, hit.month, hit.day)
        except ValueError:
            continue
        found.append(d)
    if not found:
        return None, None, "invalid"
    inside = [d for d in found if lo <= d <= hi]
    if hit.year:
        d = found[0]
        cat = "course" if inside else "citation"
    else:
        if len(inside) != 1:
            return None, None, "ambiguous"
        d = inside[0]
        cat = "course"
    end = None
    if hit.day2 is not None:
        try:
            end = dt.date(d.year, d.month, hit.day2)
        except ValueError:
            return d, None, "ambiguous"
        if end < d:
            return d, None, "ambiguous"
    return d, end, cat


def weekday_mismatch(hit: DateHit, d: dt.date) -> bool:
    return hit.weekday is not None and hit.weekday != d.weekday()


# ---------------------------------------------------------------------------
# Term labels (Fall 2026, Fa26, FA26 ...)
# ---------------------------------------------------------------------------
SEASONS = {"fall": ["Fall", "Fa", "F", "FA", "Aut", "Autumn"],
           "spring": ["Spring", "Sp", "S", "SP", "Spr"],
           "summer": ["Summer", "Su", "SU", "Sum", "Su"],
           "winter": ["Winter", "Wi", "W", "WI", "Win"]}


def term_label_regex(season: str, year: int) -> re.Pattern:
    words = sorted({w for w in SEASONS[season.lower()]}, key=len, reverse=True)
    alt = "|".join(re.escape(w) for w in words)
    yy = f"{year % 100:02d}"
    # Fall 2026 / Fall-2026 / FALL2026 / Fa26 / FA26 / F26 / Fa 26 / 2026 Fall
    return re.compile(
        rf"(?<![A-Za-z0-9])(?:(?P<a>{alt})[ _.\-]?(?P<y>{year}|{yy})|(?P<y2>{year})[ _.\-]?(?P<a2>{alt}))(?![A-Za-z0-9])",
        re.IGNORECASE)


def find_term_labels(text: str, season: str, year: int):
    out = []
    for m in term_label_regex(season, year).finditer(text):
        out.append((m.start(), m.end(), m.group(0)))
    return out


# ---------------------------------------------------------------------------
# Plan helpers
# ---------------------------------------------------------------------------

def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def dump_json(obj, p):
    Path(p).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def d(s):
    return dt.date.fromisoformat(s) if isinstance(s, str) else s


def term_window(term: dict, pad_days: int = 45) -> tuple[dt.date, dt.date]:
    first = d(term["first_day"])
    last = d(term["last_day"])
    finals = term.get("finals") or []
    end = max([last] + [d(x) for x in finals])
    extra = [d(x) for x in term.get("canvas_bounds", [])]
    lo = min([first] + extra) - dt.timedelta(days=pad_days)
    hi = max([end] + extra) + dt.timedelta(days=pad_days)
    return lo, hi


def holiday_name(term: dict, day: dt.date) -> str | None:
    for h in term.get("holidays", []):
        if d(h["start"]) <= day <= d(h.get("end", h["start"])):
            return h["name"]
    return None


WD_CODES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def meeting_weekdays(term: dict) -> set[int]:
    return {WD_CODES[x[:3].lower()] for x in term.get("meeting_days", [])}


def meeting_dates(term: dict) -> list[dt.date]:
    wds = meeting_weekdays(term)
    cur, last = d(term["first_day"]), d(term["last_day"])
    out = []
    while cur <= last:
        if cur.weekday() in wds and not holiday_name(term, cur):
            out.append(cur)
        cur += dt.timedelta(days=1)
    return out


def norm_stem(name: str) -> str:
    stem = Path(name).stem
    stem = unicodedata.normalize("NFKC", stem).lower()
    return re.sub(r"[^a-z0-9]+", "", stem)


def fmt_day(x: dt.date) -> str:
    return f"{x.isoformat()} ({x.strftime('%a')})"


SEASON_FORMS = {"fall": ("Fall", "Fa", "F"), "spring": ("Spring", "Sp", "S"),
                "summer": ("Summer", "Su", "S"), "winter": ("Winter", "Wi", "W")}


def map_term_label(token: str, old_season: str, old_year: int, new_season: str, new_year: int) -> str:
    """Rewrite a label like 'Fa26' or 'Fall 2026' into the new term, same shape."""
    m = term_label_regex(old_season, old_year).fullmatch(token)
    if not m:
        raise ValueError(f"{token!r} is not a {old_season} {old_year} label")
    a = m.group("a") or m.group("a2")
    y = m.group("y") or m.group("y2")
    full, two, one = SEASON_FORMS[new_season.lower()]
    low = a.lower()
    if low in ("fall", "spring", "summer", "winter", "autumn"):
        s = full
    elif len(a) == 1:
        s = one
    elif len(a) == 2:
        s = two
    else:
        s = full[:3]
    s = _case_like(a, s)
    ny = str(new_year) if len(y) == 4 else f"{new_year % 100:02d}"
    if m.group("a"):
        sep = token[len(a):len(token) - len(y)]
        return s + sep + ny
    sep = token[len(y):len(token) - len(a)]
    return ny + sep + s


def season_from_title(title: str):
    m = re.search(r"\b(Fall|Spring|Summer|Winter)\s*[-_ ]?\s*(20\d{2})\b", title or "", re.IGNORECASE)
    if not m:
        return None, None
    return m.group(1).lower(), int(m.group(2))


SEASON_DEFAULT_WINDOW = {  # month/day bounds used before the instructor confirms the calendar
    "fall": ((8, 1), (12, 31)), "spring": ((1, 1), (5, 31)),
    "summer": ((5, 15), (8, 31)), "winter": ((12, 1), (1, 31)),
}


def provisional_window(season: str, year: int, extra_dates=()) -> tuple[dt.date, dt.date]:
    (m1, d1), (m2, d2) = SEASON_DEFAULT_WINDOW[season]
    lo = dt.date(year, m1, d1)
    hi = dt.date(year + (1 if (m2, d2) < (m1, d1) else 0), m2, d2)
    for x in extra_dates:
        lo, hi = min(lo, x), max(hi, x)
    return lo - dt.timedelta(days=30), hi + dt.timedelta(days=30)
