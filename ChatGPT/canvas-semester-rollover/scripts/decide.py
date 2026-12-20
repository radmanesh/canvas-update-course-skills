#!/usr/bin/env python3
"""Step 3: record the instructor's decisions in plan.json.

Only record what the instructor actually said. Examples:
  python decide.py --work W --set G03=A G04=2027-01-29 G13=keep G08=C
  python decide.py --work W --set G08=2027-03-15..2027-03-19
  python decide.py --work W --set L1=Sp27 L2="Spring 2027" rename=yes
  python decide.py --work W --set "pdf:pkg:web_resources/x.pdf=keep"
  python decide.py --work W --time G03=10:30            # new local time for Canvas fields on that date
  python decide.py --work W --time-all 09:00=10:30      # meeting time moved for every Canvas field at 09:00
  python decide.py --work W --replace "8:00a to 10:00a" "10:30a to 12:30p" "src:ISE 4383.5383 Fa26 syllabus.docx"
  python decide.py --work W --override "src:x.docx#3=keep"
  python decide.py --work W --accept-recommended G01,G02   # only after the instructor said so
  python decide.py --work W --from-xlsx W/review.xlsx
  python decide.py --work W --status
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import d, dump_json, fmt_day, holiday_name, load_json, term_window  # noqa: E402

TIME_FMT = ("%H:%M", "%H:%M:%S")


def parse_time(s):
    for f in TIME_FMT:
        try:
            return dt.datetime.strptime(s, f).time()
        except ValueError:
            pass
    raise SystemExit(f"bad time {s!r}; use HH:MM (24h)")


def set_group(plan, g, value, new_win):
    v = value.strip()
    if v.lower() == "keep":
        g["decision"] = {"action": "keep"}
        return
    opt = next((o for o in g["options"] if o["label"].lower() == v.lower()), None)
    if opt:
        if not opt.get("date"):
            g["decision"] = {"action": "keep"}
        else:
            g["decision"] = {"action": "set", "date": opt["date"], "end": opt.get("end"), "via": opt["label"]}
        return
    if ".." in v:
        a, b = (x.strip() for x in v.split("..", 1))
        start, end = d(a), d(b)
        if end < start:
            raise SystemExit(f"{g['id']}: range end before start")
        if g["kind"] != "range":
            raise SystemExit(f"{g['id']} is a single date, not a range")
        g["decision"] = {"action": "set", "date": start.isoformat(), "end": end.isoformat(), "via": "explicit"}
    else:
        try:
            day = d(v)
        except ValueError:
            raise SystemExit(f"{g['id']}: {v!r} is not an option letter, YYYY-MM-DD, or keep")
        if g["kind"] == "range":
            raise SystemExit(f"{g['id']} is a range; give START..END")
        g["decision"] = {"action": "set", "date": day.isoformat(), "end": None, "via": "explicit"}
    day = d(g["decision"]["date"])
    if not (new_win[0] <= day <= new_win[1]):
        raise SystemExit(f"{g['id']}: {day} is outside the new term window {new_win}. "
                         "If the instructor really wants this, edit plan.json by hand and say why.")


def apply_pairs(plan, pairs):
    groups = {g["id"]: g for g in plan["groups"]}
    labels = {x["id"]: x for x in plan["labels"]}
    pdfs = {p["file_id"]: p for p in plan["pdfs"]}
    new_win = term_window(plan["new_term"], 45)
    for pair in pairs:
        if "=" not in pair:
            raise SystemExit(f"expected KEY=VALUE, got {pair!r}")
        key, val = pair.rsplit("=", 1) if pair.startswith("pdf:") else pair.split("=", 1)
        if key in groups:
            set_group(plan, groups[key], val, new_win)
        elif key in labels:
            labels[key]["decision"] = {"action": "keep"} if val.lower() == "keep" else {"action": "set", "text": val}
        elif key == "rename":
            if val.lower() not in ("yes", "no"):
                raise SystemExit("rename=yes or rename=no")
            plan["rename"]["decision"] = val.lower()
        elif key.startswith("pdf:"):
            fid = key[4:]
            if fid not in pdfs:
                raise SystemExit(f"unknown pdf {fid}; see plan.json pdfs")
            if val.lower() == "keep":
                pdfs[fid]["decision"] = {"action": "keep"}
            elif val.startswith("src:"):
                if Path(val).suffix.lower() not in (".docx", ".doc", ".odt", ".rtf", ".txt", ".pptx", ".ppt",
                                                    ".odp", ".xlsx", ".xls", ".ods", ".tex", ".md"):
                    raise SystemExit(f"{val}: this format cannot be rendered to PDF here; "
                                     "use file:<path> with a PDF the instructor made")
                pdfs[fid]["decision"] = {"action": "render", "source": val}
            elif val.startswith("file:"):
                pdfs[fid]["decision"] = {"action": "provided", "path": val[5:]}
            else:
                raise SystemExit("pdf decision must be keep, src:<source id>, or file:<path to a new PDF>")
        else:
            raise SystemExit(f"unknown key {key!r}")


def status(plan):
    problems, warnings = [], []
    kept_pdfs = {p["file_id"] for p in plan["pdfs"] if (p["decision"] or {}).get("action") == "keep"}
    for g in plan["groups"]:
        if not g["decision"]:
            if g["members"] and all(m.get("file_id") in kept_pdfs for m in g["members"]):
                warnings.append(f"{g['id']} ({g['key']}) only appears in PDFs kept unchanged; no date needed")
            else:
                problems.append(f"{g['id']} ({g['key']}) has no decision")
    for lab in plan["labels"]:
        if not lab["decision"]:
            problems.append(f"{lab['id']} label '{lab['old']}' has no decision")
    if plan["rename"]["decision"] is None:
        problems.append("rename=yes/no not decided")
    for p in plan["pdfs"]:
        if not p["decision"]:
            problems.append(f"PDF {p['name']} ({p['status']}) has no decision")
    new = plan["new_term"]
    chosen = []
    for g in plan["groups"]:
        dec = g["decision"] or {}
        if dec.get("action") != "set":
            continue
        day = d(dec["date"])
        h = holiday_name(new, day)
        if h and g["kind"] != "range":
            was = holiday_name(plan["old_term"], d(g["old"])) if g["kind"] == "date" else None
            warnings.append(f"{g['id']} -> {fmt_day(day)} falls on {h}"
                            + (f" (the old date was also a holiday: {was})" if was else ""))
        if day.weekday() >= 5 and g["kind"] != "range":
            warnings.append(f"{g['id']} -> {fmt_day(day)} is a weekend")
        chosen.append((g, day))
    for (g1, d1), (g2, d2) in zip(chosen, chosen[1:]):
        if g1["kind"] == g2["kind"] == "date" and d2 < d1:
            warnings.append(f"order changed: {g1['id']} {g1['old']} -> {d1}, but {g2['id']} {g2['old']} -> {d2}")
    seen = {}
    for g, day in chosen:
        if g["kind"] == "date":
            if day in seen:
                warnings.append(f"{g['id']} and {seen[day]} now share {day}")
            seen[day] = g["id"]
    # per-owner ordering (unlock <= due <= lock) using the chosen dates
    inv = load_json(plan["inventory"])
    tz_fields = {}
    mapping = {g["key"]: g for g in plan["groups"] if g["kind"] == "date"}
    for f in inv["canvas_fields"]:
        g = mapping.get(f["local_date"])
        if not g or not g["decision"]:
            continue
        new_day = d(g["decision"]["date"]) if g["decision"]["action"] == "set" else d(f["local_date"])
        t = plan["time_changes"].get(g["id"]) or plan["time_changes"].get("*", {}).get(f["local_time"] or "", None) \
            or f["local_time"] or "00:00:00"
        tz_fields.setdefault(f["file"], {})[f["field"]] = dt.datetime.combine(new_day, parse_time(t))
    for fpath, fields in tz_fields.items():
        u, du, lo = fields.get("unlock_at"), fields.get("due_at"), fields.get("lock_at")
        if u and du and u > du:
            problems.append(f"{fpath}: unlock_at {u} would be after due_at {du}")
        if du and lo and du > lo:
            problems.append(f"{fpath}: due_at {du} would be after lock_at {lo}")
        if u and lo and u > lo:
            problems.append(f"{fpath}: unlock_at {u} would be after lock_at {lo}")
    return problems, warnings


def from_xlsx(plan, path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    if "ReviewID" not in wb.sheetnames or wb["ReviewID"]["A1"].value != plan.get("review_id"):
        sys.exit("Wrong or outdated spreadsheet. Use review.xlsx from the current proposal.")
    for sheet, records in (("Dates", plan["groups"]), ("Labels", plan["labels"])):
        if sheet not in wb.sheetnames:
            sys.exit(f"Missing review sheet: {sheet}")
        ids = [row[0] for row in wb[sheet].iter_rows(min_row=2, values_only=True) if any(row)]
        if len(ids) != len(records) or set(ids) != {r["id"] for r in records}:
            sys.exit(f"Review IDs changed in {sheet}. Restore the original rows.")
    pairs = []
    for row in wb["Dates"].iter_rows(min_row=2, max_col=10, values_only=True):
        gid, dec = row[0], row[9]
        if gid and dec not in (None, ""):
            val = dec.date().isoformat() if hasattr(dec, "date") else str(dec).strip()
            pairs.append(f"{gid}={val}")
    if "Labels" in wb.sheetnames:
        for row in wb["Labels"].iter_rows(min_row=2, max_col=6, values_only=True):
            if row[0] and row[5] not in (None, ""):
                pairs.append(f"{row[0]}={str(row[5]).strip()}")
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--set", nargs="*", default=[])
    ap.add_argument("--time", nargs="*", default=[], help="GID=HH:MM")
    ap.add_argument("--time-all", nargs="*", default=[], help="OLD=NEW local times, e.g. 09:00=10:30")
    ap.add_argument("--replace", nargs=3, action="append", default=[], metavar=("FIND", "REPLACE", "FILE_ID_OR_*"))
    ap.add_argument("--override", nargs="*", default=[], help="OCCURRENCE_ID=keep|YYYY-MM-DD")
    ap.add_argument("--fill", nargs=3, action="append", default=[], metavar=("ASSIGNMENT_TITLE", "FIELD", "LOCAL"),
                    help='fill an EMPTY Canvas field, e.g. "Grad Project Proposal" due_at "2027-03-12 09:00"')
    ap.add_argument("--accept-recommended", help="comma list of group ids, or 'all-remaining'")
    ap.add_argument("--from-xlsx")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    work = Path(args.work)
    plan = load_json(work / "plan.json")
    pairs = list(args.set)
    if args.from_xlsx:
        pairs += from_xlsx(plan, args.from_xlsx)
    apply_pairs(plan, pairs)
    if args.accept_recommended:
        ids = None if args.accept_recommended == "all-remaining" else set(args.accept_recommended.split(","))
        kept_pdfs = {p["file_id"] for p in plan["pdfs"] if (p["decision"] or {}).get("action") == "keep"}
        known = {g["id"] for g in plan["groups"]}
        if ids and ids - known:
            raise SystemExit(f"unknown group(s): {', '.join(sorted(ids - known))}")
        for g in plan["groups"]:
            if ids is None:
                if g["decision"]:
                    continue
                if g["members"] and all(m.get("file_id") in kept_pdfs for m in g["members"]):
                    continue  # only in PDFs kept unchanged; nothing to decide
            elif g["id"] not in ids:
                continue
            if not g["recommended"]:
                raise SystemExit(f"{g['id']} has no recommended option; the instructor must choose")
            set_group(plan, g, g["recommended"], term_window(plan["new_term"], 45))
            g["decision"]["via"] = (g["decision"].get("via") or g["recommended"]) + " (accepted recommendation)"
    for t in args.time:
        gid, hhmm = t.split("=", 1)
        parse_time(hhmm)
        if gid not in {g["id"] for g in plan["groups"]}:
            raise SystemExit(f"unknown group {gid}")
        plan["time_changes"][gid] = hhmm if hhmm.count(":") == 2 else hhmm + ":00"
    for t in args.time_all:
        a, b = t.split("=", 1)
        a = a if a.count(":") == 2 else a + ":00"
        b = b if b.count(":") == 2 else b + ":00"
        parse_time(a), parse_time(b)
        plan["time_changes"].setdefault("*", {})[a] = b
    for find, repl, scope in args.replace:
        if not find:
            raise SystemExit("--replace needs a non-empty FIND")
        plan["extra_replacements"].append({"find": find, "replace": repl, "scope": scope})
    if args.fill:
        from zoneinfo import ZoneInfo
        from common import local_to_canvas_utc
        inv = load_json(plan["inventory"])
        import textio
        for title, field, local in args.fill:
            a = [x for x in inv["assignments"] if x["title"] == title]
            if len(a) != 1:
                raise SystemExit(f"--fill: need exactly one assignment titled {title!r}, found {len(a)}")
            p = Path(inv["original"]) / a[0]["file"]
            tree = textio.xml_parse(p)
            el = next((c for c in tree.getroot() if isinstance(c.tag, str) and textio.local(c.tag) == field), None)
            if el is None:
                raise SystemExit(f"--fill: {title} has no <{field}> element; set it in Canvas after import")
            if (el.text or "").strip():
                raise SystemExit(f"--fill: {title} {field} already has a value; decide its date group instead")
            when = dt.datetime.strptime(local, "%Y-%m-%d %H:%M")
            nw = term_window(plan["new_term"], 45)
            if not (nw[0] <= when.date() <= nw[1]):
                raise SystemExit(f"--fill: {when.date()} is outside the new term")
            value = local_to_canvas_utc(when.date(), when.time(), ZoneInfo(plan["timezone"]))
            plan.setdefault("canvas_fills", [])
            plan["canvas_fills"] = [f for f in plan["canvas_fills"] if not (f["file"] == a[0]["file"] and f["field"] == field)]
            plan["canvas_fills"].append({"file": a[0]["file"], "path": tree.getelementpath(el), "field": field,
                                         "owner": title, "value": value, "local": local})
    for o in args.override:
        oid, val = o.rsplit("=", 1)
        plan["occurrence_overrides"][oid] = "keep" if val.lower() == "keep" else d(val).isoformat()
    dump_json(plan, work / "plan.json")

    problems, warnings = status(plan)
    decided = sum(1 for g in plan["groups"] if g["decision"])
    print(f"{decided}/{len(plan['groups'])} date groups decided.")
    for g in plan["groups"]:
        dec = g["decision"]
        if dec:
            tgt = "keep" if dec["action"] == "keep" else dec["date"] + (f"..{dec['end']}" if dec.get("end") else "")
            print(f"  {g['id']} {g['key']} -> {tgt}  ({dec.get('via', '')})")
    if plan["time_changes"]:
        print("Time changes:", plan["time_changes"])
    if plan["extra_replacements"]:
        print("Text replacements:", plan["extra_replacements"])
    for f in plan.get("canvas_fills", []):
        print(f"Fill: {f['owner']} {f['field']} = {f['local']} local")
    for w in warnings:
        print("WARNING:", w)
    for p in problems:
        print("OPEN:", p)
    if not problems:
        print("READY: all decisions recorded. Show the summary to the instructor before apply.py.")
    sys.exit(0 if (not problems or not args.status) else 2)


if __name__ == "__main__":
    main()
