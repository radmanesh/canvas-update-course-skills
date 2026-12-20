#!/usr/bin/env python3
"""Step 0: write a term calendar JSON from facts the instructor confirmed.

Every value passed here must come from the instructor (or from a registrar
page the instructor looked at and confirmed). Nothing is defaulted except
season/year, which are read from the label.

  python make_term.py --out W/new_term.json --label "Spring 2027" \
      --first 2027-01-19 --last 2027-05-07 --meets MWF \
      --holiday "MLK Day=2027-01-18" --holiday "Spring break=2027-03-15..2027-03-19" \
      --finals 2027-05-10..2027-05-14 --tz America/Chicago \
      --source "registrar page URL, confirmed by instructor 2026-09-16"
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

SEASONS = {"spring": "spring", "summer": "summer", "fall": "fall", "autumn": "fall", "winter": "winter"}
LETTERS = {"M": "Mon", "T": "Tue", "W": "Wed", "R": "Thu", "F": "Fri", "S": "Sat", "U": "Sun"}
NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}


def day(s):
    try:
        return dt.date.fromisoformat(s.strip())
    except ValueError:
        sys.exit(f"bad date {s!r}; use YYYY-MM-DD")


def parse_meets(s):
    s = s.strip()
    if "," in s or " " in s:
        parts = [p for p in re.split(r"[,\s]+", s) if p]
        out = []
        for p in parts:
            k = p[:3].lower()
            if k not in NAMES:
                sys.exit(f"unknown weekday {p!r}")
            out.append(NAMES[k])
        return out
    # compact letters: MWF, TR, MTWRF. "Th" is accepted for Thursday.
    s = s.replace("Th", "R").replace("TH", "R").replace("Su", "U").replace("Sa", "S")
    out = []
    for ch in s:
        if ch.upper() not in LETTERS:
            sys.exit(f"unknown weekday letter {ch!r} in {s!r} (use M T W R F S U, R = Thursday)")
        out.append(LETTERS[ch.upper()])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", required=True, help='e.g. "Spring 2027"')
    ap.add_argument("--first", required=True, help="first day of classes")
    ap.add_argument("--last", required=True, help="last day of classes (not finals)")
    ap.add_argument("--meets", required=True, help="MWF, TR, or Mon,Wed")
    ap.add_argument("--holiday", action="append", default=[], help='"Name=YYYY-MM-DD" or "Name=START..END"')
    ap.add_argument("--no-holidays", action="store_true", help="the instructor confirmed there are none")
    ap.add_argument("--finals", help="START..END of finals week")
    ap.add_argument("--canvas-bounds", help="START..END if the Canvas term dates differ from classes")
    ap.add_argument("--tz", required=True, help="IANA zone, e.g. America/Chicago")
    ap.add_argument("--source", required=True, help="where the dates came from and who confirmed them")
    a = ap.parse_args()

    m = re.fullmatch(r"\s*([A-Za-z]+)\s+(\d{4})\s*", a.label)
    if not m or m.group(1).lower() not in SEASONS:
        sys.exit('label must look like "Spring 2027"')
    try:
        ZoneInfo(a.tz)
    except Exception:
        sys.exit(f"unknown time zone {a.tz!r}")
    if not a.holiday and not a.no_holidays:
        sys.exit("no holidays given. Ask the instructor; pass --no-holidays only if they confirmed there are none.")

    first, last = day(a.first), day(a.last)
    if first >= last:
        sys.exit("first day must be before last day")
    term = {"label": f"{m.group(1).title()} {m.group(2)}", "season": SEASONS[m.group(1).lower()],
            "year": int(m.group(2)), "first_day": first.isoformat(), "last_day": last.isoformat(),
            "meeting_days": parse_meets(a.meets), "holidays": [], "timezone": a.tz, "source": a.source}

    def rng(s, what):
        x, _, y = s.partition("..")
        x, y = day(x), day(y or x)
        if y < x:
            sys.exit(f"{what}: end before start")
        return x, y

    for h in a.holiday:
        if "=" not in h:
            sys.exit(f"holiday {h!r} must be Name=DATE or Name=START..END")
        name, val = h.rsplit("=", 1)
        x, y = rng(val, name)
        if y < first - dt.timedelta(days=14) or x > last + dt.timedelta(days=21):
            sys.exit(f"holiday {name} ({x}..{y}) is far outside {first}..{last}; check the year")
        e = {"name": name.strip(), "start": x.isoformat()}
        if y != x:
            e["end"] = y.isoformat()
        term["holidays"].append(e)
    if a.finals:
        x, y = rng(a.finals, "finals")
        if x <= last:
            print(f"note: finals start {x} is on or before the last class day {last}; confirm with the instructor")
        term["finals"] = [x.isoformat(), y.isoformat()]
    if a.canvas_bounds:
        x, y = rng(a.canvas_bounds, "canvas bounds")
        term["canvas_bounds"] = [x.isoformat(), y.isoformat()]

    n_weeks = ((last - first).days // 7) + 1
    Path(a.out).write_text(json.dumps(term, indent=2), encoding="utf-8")
    print(f"wrote {a.out}: {term['label']} {first:%a %b %d} to {last:%a %b %d, %Y} "
          f"(~{n_weeks} weeks), meets {', '.join(term['meeting_days'])}, "
          f"{len(term['holidays'])} holiday(s), finals {term.get('finals', 'not given')}")


if __name__ == "__main__":
    main()
