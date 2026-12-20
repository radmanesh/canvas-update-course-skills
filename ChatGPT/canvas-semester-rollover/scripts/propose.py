#!/usr/bin/env python3
"""Step 2: turn the inventory plus two confirmed term calendars into a review plan.

Usage:
  python propose.py --work WORKDIR --old-term old_term.json --new-term new_term.json

Writes WORKDIR/plan.json, WORKDIR/review.md and WORKDIR/review.xlsx.
Nothing is decided here: every course date gets options and decision = null.
"""
from __future__ import annotations

import argparse
import uuid
import collections
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (DateHit, d, dump_json, fmt_day, holiday_name, load_json,  # noqa: E402
                    map_term_label, meeting_dates, meeting_weekdays, resolve_hit, term_window)

ONE = dt.timedelta(days=1)
REQUIRED_TERM_KEYS = ("label", "season", "year", "first_day", "last_day", "meeting_days", "holidays", "timezone")


def check_term(t, name):
    missing = [k for k in REQUIRED_TERM_KEYS if k not in t]
    if missing:
        sys.exit(f"{name} is missing {missing}. Ask the instructor; do not invent values.")
    if d(t["first_day"]) >= d(t["last_day"]):
        sys.exit(f"{name}: first_day must be before last_day")
    if not t["meeting_days"]:
        sys.exit(f"{name}: meeting_days is empty (use the days the class meets, e.g. [\"Mon\",\"Wed\",\"Fri\"])")
    meeting_weekdays(t)  # raises on typos
    for h in t["holidays"]:
        if d(h["start"]) > d(h.get("end", h["start"])):
            sys.exit(f"{name}: holiday {h['name']} ends before it starts")


def monday(x):
    return x - dt.timedelta(days=x.weekday())


def flags_for(c, old_date, old, new, new_win):
    f = []
    h = holiday_name(new, c)
    if h and not holiday_name(old, old_date):  # a holiday replacing a holiday is expected
        f.append(f"holiday: {h}")
    if c.weekday() >= 5:
        f.append("weekend")
    old_is_class = old_date.weekday() in meeting_weekdays(old) and not holiday_name(old, old_date) \
        and d(old["first_day"]) <= old_date <= d(old["last_day"])
    if old_is_class and c.weekday() not in meeting_weekdays(new):
        f.append("not a class day")
    in_old_classes = d(old["first_day"]) <= old_date <= d(old["last_day"])
    if in_old_classes and not (d(new["first_day"]) <= c <= d(new["last_day"])):
        f.append("outside class days")
    fin_old, fin_new = old.get("finals"), new.get("finals")
    if fin_old and fin_new:
        in_old_f = d(fin_old[0]) <= old_date <= d(fin_old[-1])
        in_new_f = d(fin_new[0]) <= c <= d(fin_new[-1])
        if in_new_f and not in_old_f:
            f.append("in finals week")
        if in_old_f and not in_new_f:
            f.append("not in finals week")
    if not (new_win[0] <= c <= new_win[1]):
        f.append("outside new term")
    return f


def options_for(old_date, old, new, new_win):
    of, ol, nf, nl = d(old["first_day"]), d(old["last_day"]), d(new["first_day"]), d(new["last_day"])
    wd = old_date.weekday()
    raw = []
    w = (monday(old_date) - monday(of)).days // 7
    a = monday(nf) + dt.timedelta(weeks=w, days=wd)
    raw.append((a, f"same weekday in week {w + 1} of the term" if w >= 0
                else f"same weekday, {-w} week(s) before week 1"))
    we = (monday(ol) - monday(old_date)).days // 7
    e = monday(nl) - dt.timedelta(weeks=we) + dt.timedelta(days=wd)
    raw.append((e, f"same weekday, {we} week(s) before the last class week" if we >= 0
                else f"same weekday, {-we} week(s) after the last class week"))
    if old_date > of + (ol - of) / 2:
        raw[0], raw[1] = raw[1], raw[0]
    om, nm = meeting_dates(old), meeting_dates(new)
    same_rate = len(meeting_weekdays(old)) == len(meeting_weekdays(new))

    def map_index(k):
        # Same pattern (MWF -> MWF): meeting #k stays #k. Different pattern
        # (MWF -> TR): keep the same relative position in the sequence, since
        # "meeting #16" of a 3-per-week course is much later in a 2-per-week one.
        if same_rate:
            return k if k < len(nm) else None
        if len(om) < 2 or len(nm) < 2:
            return None
        return round(k * (len(nm) - 1) / (len(om) - 1))

    def meeting_label(k, j):
        if same_rate:
            return f"same class meeting (#{k + 1})"
        return f"same point in the class sequence (meeting {k + 1} of {len(om)} -> {j + 1} of {len(nm)})"

    week_opts = []
    if om and nm and old_date in om and a not in nm and nf <= a <= nl:
        wk = [x for x in nm if monday(x) == monday(a)]
        near = sorted(wk, key=lambda x: (abs((x - a).days), x < a))[:2]
        week_opts = [(x, f"class meeting in the same week (week {w + 1})") for x in near]
    if not same_rate:
        raw.extend(week_opts)  # different pattern: the same week is the most natural anchor
    if om and nm:
        b = None
        if old_date in om:
            k = om.index(old_date)
            j = map_index(k)
            if j is not None:
                b, why = nm[j], meeting_label(k, j)
        else:
            before = [x for x in om if x < old_date]
            if before and old_date <= ol + dt.timedelta(days=7):
                k = len(before) - 1
                j = map_index(k)
                if j is not None:
                    b = nm[j] + (old_date - before[-1])
                    why = f"{(old_date - before[-1]).days} day(s) after " + (
                        f"class meeting #{j + 1}" if same_rate else meeting_label(k, j))
            elif not before:
                b = nm[0] - (om[0] - old_date)
                why = f"{(om[0] - old_date).days} day(s) before the first class"
        if b:
            raw.append((b, why))
    if same_rate:
        raw.extend(week_opts)
    span_o, span_n = (ol - of).days, (nl - nf).days
    frac = (old_date - of).days / span_o
    p = nf + dt.timedelta(days=round(frac * span_n))
    p = p + dt.timedelta(days=(wd - p.weekday() + 3) % 7 - 3)
    raw.append((p, f"same fraction of the term ({frac:.0%}), same weekday"))

    opts = []
    for c, why in raw:
        hit = next((o for o in opts if o["date"] == c.isoformat()), None)
        if hit:
            hit["why"] += "; also " + why
            continue
        opts.append({"date": c.isoformat(), "why": why, "flags": flags_for(c, old_date, old, new, new_win)})
    opts.sort(key=lambda o: len(o["flags"]) > 0)
    if old_date.weekday() < 5:
        # A weekend is not a plausible stand-in for a weekday deadline.
        weekday_opts = [o for o in opts if "weekend" not in o["flags"]]
        if weekday_opts:
            opts = weekday_opts
    if len(opts) < 2 and nm and nf <= d(opts[0]["date"]) <= nl:
        # Offer the neighbouring class meetings so there is a real choice.
        base = d(opts[0]["date"])
        prev_m = [x for x in nm if x < base][-1:]
        next_m = [x for x in nm if x > base][:1]
        for c, why in [(x, "next class meeting after that") for x in next_m] + \
                      [(x, "previous class meeting before that") for x in prev_m]:
            if c.isoformat() not in {o["date"] for o in opts}:
                opts.append({"date": c.isoformat(), "why": f"{why} ({fmt_day(base)})", "neighbor": True,
                             "flags": flags_for(c, old_date, old, new, new_win)})
    if all(o["flags"] for o in opts):
        base = d(opts[0]["date"])
        for step in range(1, 11):
            for c in (base - step * ONE, base + step * ONE):
                if not flags_for(c, old_date, old, new, new_win):
                    opts.append({"date": c.isoformat(),
                                 "why": f"nearest date to {fmt_day(base)} with no conflicts",
                                 "flags": []})
                    break
            else:
                continue
            break
    for i, o in enumerate(opts):
        o["label"] = "ABCDEFG"[i]
    return opts


def range_options(start, end, old, new, new_win):
    opts = []
    base = options_for(start, old, new, new_win)
    span = end - start
    old_h = [h for h in old["holidays"] if d(h["start"]) <= end and start <= d(h.get("end", h["start"]))]
    for o in [x for x in base if not x.get("neighbor")][:2]:
        s = d(o["date"])
        e = s + span
        fl = [x for x in o["flags"] if not x.startswith("holiday")]
        overlaps_new = any(d(h["start"]) <= e and s <= d(h.get("end", h["start"])) for h in new["holidays"])
        if old_h and not overlaps_new:
            fl.append(f"old range was a break ({old_h[0]['name']}); this range is not a break")
        opts.append({"date": s.isoformat(), "end": e.isoformat(), "why": "shift both ends: " + o["why"],
                     "flags": fl})
    for h in sorted(new["holidays"], key=lambda h: abs((d(h["start"]) - d(base[0]["date"])).days)):
        opts.append({"date": h["start"], "end": h.get("end", h["start"]),
                     "why": f"new term break: {h['name']}"
                            + (f" (old range overlapped {old_h[0]['name']}; check the words around it)" if old_h else ""),
                     "flags": []})
    seen, out = set(), []
    for o in opts:
        k = (o["date"], o["end"])
        if k not in seen:
            seen.add(k)
            out.append(o)
    for i, o in enumerate(out):
        o["label"] = "ABCDEFG"[i]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--old-term", required=True)
    ap.add_argument("--new-term", required=True)
    args = ap.parse_args()
    work = Path(args.work)
    inv = load_json(work / "inventory.json")
    old, new = load_json(args.old_term), load_json(args.new_term)
    check_term(old, "old term")
    check_term(new, "new term")
    notes = []
    if old["timezone"] != inv["timezone"]:
        notes.append(f"Old term timezone {old['timezone']} differs from the export ({inv['timezone']}).")
    if (old["season"], int(old["year"])) != (inv["old_season"], inv["old_year"]):
        notes.append(f"Old term {old['season']} {old['year']} does not match the course title "
                     f"({inv['old_season']} {inv['old_year']}).")
    old_win, old_yl = term_window(old, 45), term_window(old, 14)
    new_win = term_window(new, 45)

    groups: dict[str, dict] = {}

    def group(key, kind, old_date, old_end=None):
        if key not in groups:
            groups[key] = {"key": key, "kind": kind, "old": old_date.isoformat() if old_date else None,
                           "old_end": old_end.isoformat() if old_end else None,
                           "members": [], "notes": [], "options": [], "decision": None}
        return groups[key]

    auto_keep = []
    for f in inv["canvas_fields"]:
        if f["category"] == "export_metadata":
            auto_keep.append({"what": f"{f['file']} {f['field']}", "value": f["value"], "why": "export timestamp"})
            continue
        day = d(f["local_date"])
        g = group(day.isoformat(), "date", day)
        g["members"].append({"source": "canvas", "id": f["id"], "owner": f["owner"], "field": f["field"],
                             "local_time": f["local_time"], "category": f["category"]})
        if f["category"] == "course_setting":
            note = "Canvas course start/end: the new course shell or SIS term usually controls these."
            if note not in g["notes"]:
                g["notes"].append(note)

    occ_category = {}
    for o in inv["occurrences"]:
        hit = DateHit(0, 0, o["text"], o["kind"], o["month"], o["day"], o["year"], o["day2"], o["weekday"])
        dd, end, cat = resolve_hit(hit, old_win, old_yl)
        occ_category[o["id"]] = cat
        member = {"source": "text", "id": o["id"], "file_id": o["file_id"], "text": o["text"],
                  "context": o["context"][:160]}
        if cat == "citation" or cat == "invalid":
            auto_keep.append({"what": o["id"], "value": o["text"], "why": f"{cat} (outside the old term)"})
            continue
        if cat == "ambiguous":
            g = group(f"ambiguous:{o['month']:02d}-{o['day']:02d}", "ambiguous", None)
            g["members"].append(member)
            g["notes"] = ["Yearless date outside the old term. Probably content, not a deadline. Decide keep or a date."]
            continue
        if end:
            g = group(f"{dd.isoformat()}..{end.isoformat()}", "range", dd, end)
        else:
            g = group(dd.isoformat(), "date", dd)
        g["members"].append(member)
        if o["final_exam_cue"]:
            n = "Looks like the final exam. Use the registrar's final exam schedule, not a shifted date."
            if n not in g["notes"]:
                g["notes"].append(n)
        if o["weekday_mismatch_in_original"]:
            g["notes"].append(f"Original text '{o['text']}' had the wrong weekday; the new text will be corrected.")

    formula_cells = []
    for c in inv["cell_dates"]:
        if c["formula"]:
            formula_cells.append(c)
            continue
        if c["category"] != "course":
            auto_keep.append({"what": c["id"], "value": c["date"], "why": "spreadsheet date outside the old term"})
            continue
        day = d(c["date"])
        g = group(day.isoformat(), "date", day)
        g["members"].append({"source": "cell", "id": c["id"], "file_id": c["file_id"], "text": f"cell {c['ref']}"})

    ordered = sorted(groups.values(), key=lambda g: (g["kind"] == "ambiguous", g["old"] or "9999", g["key"]))
    for i, g in enumerate(ordered, 1):
        g["id"] = f"G{i:02d}"
        if g["kind"] == "date":
            od = d(g["old"])
            h = holiday_name(old, od)
            if h:
                g["notes"].append(f"The old date fell on '{h}' in the old term.")
            if not (old_win[0] <= od <= old_win[1]):
                g["options"] = []
                g["notes"].append("Far outside the old term (probably left over from an older copy). "
                                  "No suggestions: ask the instructor to keep it, give a date, or delete the item in Canvas.")
            else:
                g["options"] = options_for(od, old, new, new_win)
        elif g["kind"] == "range":
            g["options"] = range_options(d(g["old"]), d(g["old_end"]), old, new, new_win)
            g["notes"].append("Date range. If the break itself changes (e.g. Thanksgiving to Spring break), "
                              "add a text replacement for the words around it.")
        else:
            g["options"] = [{"label": "KEEP", "date": None, "why": "leave the text as is", "flags": []}]
        clean = [o for o in g["options"] if not o["flags"] and o.get("date")]
        g["recommended"] = clean[0]["label"] if clean else (None if g["kind"] != "ambiguous" else "KEEP")

    # order preservation and collisions for the recommended picks
    rec = [(g, next(o for o in g["options"] if o["label"] == g["recommended"]))
           for g in ordered if g["kind"] == "date" and g["recommended"]]
    for (g1, o1), (g2, o2) in zip(rec, rec[1:]):
        if o2["date"] < o1["date"]:
            g2["notes"].append(f"Recommended option would land before {g1['id']}; order changes.")
    by_new = collections.defaultdict(list)
    for g, o in rec:
        by_new[o["date"]].append(g["id"])
    for day, ids in by_new.items():
        if len(ids) > 1:
            for g in ordered:
                if g["id"] in ids:
                    g["notes"].append(f"Recommended option merges with {', '.join(x for x in ids if x != g['id'])} on {day}.")

    labels = []
    for i, (tok, n) in enumerate(sorted(inv["labels"].items()), 1):
        try:
            prop = map_term_label(tok, inv["old_season"], inv["old_year"], new["season"], int(new["year"]))
        except ValueError:
            prop = None
        note = "single-letter season code is ambiguous (Spring/Summer)" if len(tok.strip("0123456789 -_.")) == 1 else ""
        labels.append({"id": f"L{i}", "old": tok, "count": n, "proposed": prop, "note": note, "decision": None})

    blockers = [{"file_id": p["file_id"], "name": p["name"], "status": p["status"],
                 "source": p["source"], "candidates": p["candidates"], "decision": None}
                for p in inv["pdfs"] if p["needs_update"]]
    for b in blockers:
        if b["status"] == "source matched" and Path(b["source"]).suffix.lower() in (
                ".docx", ".doc", ".odt", ".rtf", ".txt", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods",
                ".tex", ".md"):
            b["decision"] = {"action": "render", "source": b["source"]}

    plan = {
        "review_id": uuid.uuid4().hex,
        "inventory": str((work / "inventory.json").resolve()), "work": str(work.resolve()),
        "old_term": old, "new_term": new, "timezone": inv["timezone"],
        "groups": ordered, "labels": labels,
        "rename": {"candidates": inv["rename_candidates"], "decision": None if inv["rename_candidates"] else "no"},
        "pdfs": blockers, "formula_cells": formula_cells,
        "auto_keep": auto_keep, "occurrence_overrides": {}, "time_changes": {},
        "extra_replacements": [], "notes": notes, "cross_checks": inv["cross_checks"],
        "warnings": inv["warnings"],
    }
    dump_json(plan, work / "plan.json")
    md = render_review(plan)
    (work / "review.md").write_text(md, encoding="utf-8")
    write_xlsx(plan, work / "review.xlsx")
    print(md)


def _where(g, limit=4):
    parts = []
    for m in g["members"]:
        if m["source"] == "canvas":
            t = f"{m['owner']} {m['field']}" + (f" {m['local_time'][:5]}" if m["local_time"] else "")
        else:
            t = f"{m['file_id'].split(':', 1)[1]}: \"{' '.join(m['text'].split())}\""
        if t not in parts:
            parts.append(t)
    more = f" (+{len(parts) - limit} more)" if len(parts) > limit else ""
    return "; ".join(parts[:limit]) + more


def render_review(plan):
    new = plan["new_term"]
    L = [f"# Date review: {plan['old_term']['label']} to {new['label']}", "",
         f"New term {new['first_day']} to {new['last_day']}, meets {', '.join(new['meeting_days'])}, "
         f"time zone {plan['timezone']}.", "",
         "Every row needs a decision (a letter, a date, or keep). Recommended = first option with no flags.", ""]
    for g in plan["groups"]:
        head = g["old"] if g["kind"] == "date" else (f"{g['old']} to {g['old_end']}" if g["kind"] == "range" else g["key"])
        if g["kind"] == "date":
            head = fmt_day(d(g["old"]))
        L.append(f"### {g['id']}  {head}")
        L.append(f"Where: {_where(g)}")
        for n in g["notes"]:
            L.append(f"Note: {n}")
        for o in g["options"]:
            when = "keep as is" if not o.get("date") else fmt_day(d(o["date"])) + (
                f" to {fmt_day(d(o['end']))}" if o.get("end") else "")
            fl = f"  [{'; '.join(o['flags'])}]" if o["flags"] else ""
            star = "  (recommended)" if o["label"] == g["recommended"] else ""
            L.append(f"- {o['label']}: {when}: {o['why']}{fl}{star}")
        L.append("")
    if plan["labels"]:
        L.append("### Term labels")
        for lab in plan["labels"]:
            L.append(f"- {lab['id']}: '{lab['old']}' (x{lab['count']}) -> '{lab['proposed']}'"
                     + (f"  [{lab['note']}]" if lab["note"] else ""))
        L.append("")
    if plan["rename"]["candidates"]:
        L.append("### Rename files that carry the old label? (yes/no)")
        L += [f"- {c}" for c in plan["rename"]["candidates"]]
        L.append("")
    todo = [p for p in plan["pdfs"] if not p["decision"]]
    if todo:
        L.append("### PDFs that need a decision")
        L += [f"- {p['name']}: {p['status']} {p['candidates'] or ''}" for p in todo]
        L.append("")
    if plan["cross_checks"]:
        L.append("### Also ask")
        L += [f"- {c}" for c in plan["cross_checks"]]
        L.append("")
    L.append(f"Left unchanged automatically: {len(plan['auto_keep'])} citation/metadata dates "
             "(listed in plan.json under auto_keep).")
    return "\n".join(L) + "\n"


def write_xlsx(plan, path):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dates"
    head = ["ID", "Old date", "Where", "Notes", "Option A", "Option B", "Option C", "Option D",
            "Recommended", "DECISION (letter, YYYY-MM-DD, or keep)"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for g in plan["groups"]:
        opts = []
        for o in g["options"][:4]:
            s = "keep" if not o.get("date") else fmt_day(d(o["date"])) + (f" to {o['end']}" if o.get("end") else "")
            if o["flags"]:
                s += " [" + "; ".join(o["flags"]) + "]"
            opts.append(s)
        opts += [""] * (4 - len(opts))
        old = g["key"] if g["kind"] != "date" else fmt_day(d(g["old"]))
        ws.append([g["id"], old, _where(g, 10), " ".join(g["notes"]), *opts, g["recommended"] or "", ""])
    for c in ws["J"][1:]:
        c.fill = PatternFill("solid", fgColor="FFF2CC")
    for col, w in zip("ABCDEFGHIJ", (6, 20, 60, 50, 28, 28, 28, 28, 12, 22)):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("Labels")
    ws2.append(["ID", "Old label", "Count", "Proposed", "Note", "DECISION (new text or keep)"])
    for lab in plan["labels"]:
        ws2.append([lab["id"], lab["old"], lab["count"], lab["proposed"], lab["note"], ""])
    meta = wb.create_sheet("ReviewID")
    meta["A1"] = plan["review_id"]
    meta.sheet_state = "hidden"
    for sheet in (ws, ws2):
        sheet.freeze_panes = "B2"
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    wb.save(path)


if __name__ == "__main__":
    main()
