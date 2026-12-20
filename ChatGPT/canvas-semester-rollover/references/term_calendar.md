# Term calendars

`propose.py` needs two calendars: the OLD term (the one the export came from)
and the NEW term. Every suggestion is computed from them, so a wrong holiday or
a wrong first day silently produces wrong suggestions. Treat these files as
instructor-confirmed facts, never as your own estimates.

## Schema

```json
{
  "label": "Spring 2027",
  "season": "spring",
  "year": 2027,
  "first_day": "2027-01-19",
  "last_day": "2027-05-07",
  "finals": ["2027-05-10", "2027-05-14"],
  "meeting_days": ["Mon", "Wed", "Fri"],
  "holidays": [
    {"name": "MLK Day", "start": "2027-01-18"},
    {"name": "Spring break", "start": "2027-03-15", "end": "2027-03-19"}
  ],
  "timezone": "America/Chicago",
  "canvas_bounds": ["2027-01-11", "2027-05-27"],
  "source": "registrar calendar URL, confirmed by the instructor on 2026-09-16"
}
```

| key | required | meaning |
|---|---|---|
| label | yes | Human label, also used for term-label rewriting ("Fall 2026" to "Spring 2027") |
| season, year | yes | Derived from label by `make_term.py` |
| first_day | yes | First day of classes (not the Canvas course start) |
| last_day | yes | Last day of classes (not the last day of finals) |
| meeting_days | yes | Days THIS section meets. Needed for the "same class meeting" option |
| holidays | yes | Every no-class day or break. Empty list only if the instructor confirmed none |
| timezone | yes | IANA name. Canvas stores UTC; local times are computed in this zone |
| finals | no | Finals week range. Enables the "in finals week" flag |
| canvas_bounds | no | Canvas course start/end if different from classes; widens the date window |
| source | yes (via make_term) | Where the dates came from and who confirmed them |

## Building the files

Use `scripts/make_term.py`. It validates everything and refuses to run without
holidays unless `--no-holidays` is passed.

```bash
python scripts/make_term.py --out WORK/old_term.json --label "Fall 2026" \
  --first 2026-08-24 --last 2026-12-11 --meets MWF \
  --holiday "Labor Day=2026-09-07" --holiday "Thanksgiving vacation=2026-11-25..2026-11-29" \
  --finals 2026-12-14..2026-12-18 --tz America/Chicago \
  --source "OU registrar Fall 2026 calendar, confirmed by instructor"
```

`--meets` accepts `MWF`, `TR` / `TTh` (R = Thursday), or `Mon,Wed`.

## Where the values come from

The instructor usually knows only the first and last day off-hand. That is not
enough: holidays decide whether a suggested date is usable, and meeting days
decide the "same class meeting" option. Gather the rest like this:

1. **Meeting days.** Ask. The old export does not store them. You can point at
   evidence (old due dates all fall on Mon/Wed/Fri) but let the instructor say it.
2. **Holidays, breaks, finals.** If web search is available, find the
   university registrar's academic calendar for BOTH terms (official .edu page,
   not a third-party aggregator). Show the instructor what you found as a short
   list with the URL and ask them to confirm or correct it. Only then write the
   file. If you cannot search, ask the instructor for the list.
3. **Old term.** Same process for the term the export came from. The export
   title usually names it ("ISE-4383-001 - Fall 2026"); confirm.
4. **Time zone.** `inventory.py` reads it from `time_zone_edited` in the
   export. Confirm with the instructor if the course is taught in a different
   zone than the Canvas account default.
5. **Final exam slot.** Registrars publish a separate final exam schedule that
   depends on the class meeting pattern. A shifted final exam date is almost
   always wrong. Ask for the actual slot (date AND time).

Never fill a gap with a plausible guess, even if it is "obviously" right
(e.g. "Thanksgiving is always the fourth Thursday"). Ask.
