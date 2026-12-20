#!/usr/bin/env python3
"""Step 5: prove the output is consistent. Exit 1 on any error.

Usage:
  python validate.py --work WORKDIR --out OUTDIR

Checks (errors unless noted):
  - zip opens, every XML parses, manifest and file links resolve
  - no file lost or added compared with the original (renames accounted for)
  - every Canvas date field has exactly the planned value
  - unlock <= due <= lock, peer review after due, all_day_date = local due date,
    course start < end, assignment dates inside the course dates
  - every date in text files reads exactly as planned, in order
  - rendered PDFs contain exactly the planned dates (multiset), no old labels
  - no old-term label left anywhere the instructor asked to change
  - weekday names agree with their dates everywhere
  - warnings: holidays, weekends, page-count changes, PDFs kept unchanged
Writes OUTDIR/validation_report.md.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from common import (d, find_dates, holiday_name, load_json, parse_canvas_value, resolve_hit,  # noqa: E402
                    term_label_regex, term_window, weekday_mismatch)
from apply import Context, canvas_new_value  # noqa: E402
import textio  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work, out = Path(args.work), Path(args.out)
    plan = load_json(work / "plan.json")
    inv = load_json(plan["inventory"])
    applied = load_json(out / "applied_log.json")
    ctx = Context(plan, inv)
    tz = ZoneInfo(plan["timezone"])
    new = plan["new_term"]
    new_win, new_yl = term_window(new, 45), term_window(new, 14)
    errors, warns, infos = [], [], []

    # ---- 1. zip + xml + links --------------------------------------------
    pkg_zip = Path(applied["package"])
    tmp = Path(tempfile.mkdtemp())
    with zipfile.ZipFile(pkg_zip) as z:
        bad = z.testzip()
        if bad:
            errors.append(f"corrupt zip member {bad}")
        names = set(z.namelist())
        if "imsmanifest.xml" not in names:
            errors.append("imsmanifest.xml missing from package")
        z.extractall(tmp)
    trees = {}
    for p in tmp.rglob("*"):
        if p.suffix.lower() in (".xml", ".qti"):
            try:
                trees[str(p.relative_to(tmp))] = textio.xml_parse(p)
            except Exception as e:  # noqa: BLE001
                errors.append(f"XML does not parse: {p.relative_to(tmp)}: {e}")
    man = trees.get("imsmanifest.xml")
    if man is not None:
        for el in man.iter():
            if isinstance(el.tag, str) and el.get("href"):
                href = el.get("href")
                if not href.startswith("http") and href not in names:
                    errors.append(f"manifest points to a missing file: {href}")
    link_rx = re.compile(r"\$IMS-CC-FILEBASE\$/([^\"'?#<>]+)")
    for p in tmp.rglob("*"):
        if p.suffix.lower() in (".html", ".htm", ".xml", ".qti"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            for m in link_rx.finditer(txt.replace("&amp;", "&")):
                target = "web_resources/" + unquote(m.group(1))
                if target not in names:
                    errors.append(f"{p.relative_to(tmp)} links to a missing file: {target}")

    # file set compared with the original
    orig = Path(inv["original"])
    orig_names = {str(p.relative_to(orig)) for p in orig.rglob("*") if p.is_file()}
    ren = dict(applied["renamed"])
    expected_names = {ren.get(n, n) for n in orig_names}
    file_names = {n for n in names if not n.endswith("/")}
    for n in sorted(expected_names - file_names):
        errors.append(f"file missing from new package: {n}")
    for n in sorted(file_names - expected_names):
        errors.append(f"unexpected extra file in new package: {n}")

    # ---- 2. canvas fields ----------------------------------------------------
    values = collections.defaultdict(dict)
    for f in inv["canvas_fields"]:
        if f["category"] == "export_metadata":
            continue
        tree = trees.get(f["file"])
        el = tree.getroot().find(f["path"]) if tree is not None else None
        got = (el.text or "").strip() if el is not None else None
        want = canvas_new_value(ctx, f)
        if got != want:
            errors.append(f"{f['owner']} {f['field']}: expected {want}, found {got}")
            continue
        kind, parsed = parse_canvas_value(got)
        local = parsed.astimezone(tz) if kind == "datetime" else parsed
        values[f["file"]][f["field"]] = local
        values[f["file"]]["_owner"] = f["owner"]
        day = local.date() if kind == "datetime" else local
        if f["category"] == "canvas_date":
            h = holiday_name(new, day)
            if h:
                warns.append(f"{f['owner']} {f['field']} is on {h} ({day})")
            if day.weekday() >= 5:
                warns.append(f"{f['owner']} {f['field']} is on a weekend ({day})")
    for fill in plan.get("canvas_fills", []):
        tree = trees.get(fill["file"])
        el = tree.getroot().find(fill["path"]) if tree is not None else None
        if el is None or (el.text or "").strip() != fill["value"]:
            errors.append(f"{fill['owner']} {fill['field']}: fill expected {fill['value']}, found "
                          f"{el.text if el is not None else 'no element'}")
        else:
            values[fill["file"]][fill["field"]] = parse_canvas_value(fill["value"])[1].astimezone(tz)
            values[fill["file"]]["_owner"] = fill["owner"]
    course = values.get("course_settings/course_settings.xml", {})
    cstart, cend = course.get("start_at"), course.get("conclude_at")
    if cstart and cend and cstart >= cend:
        errors.append(f"course start {cstart} is not before course end {cend}")
    for file, v in values.items():
        o = v.get("_owner")
        u, du, lo, pr = v.get("unlock_at"), v.get("due_at"), v.get("lock_at"), v.get("peer_reviews_due_at")
        if u and du and u > du:
            errors.append(f"{o}: available from {u} but due {du}")
        if du and lo and du > lo:
            errors.append(f"{o}: due {du} but locks {lo}")
        if u and lo and u > lo:
            errors.append(f"{o}: available from {u} but locks {lo}")
        if pr and du and pr < du:
            errors.append(f"{o}: peer reviews due {pr} before assignment due {du}")
        if du and v.get("all_day_date") and v["all_day_date"] != du.date():
            errors.append(f"{o}: all_day_date {v['all_day_date']} does not match local due date {du.date()}")
        for k in ("unlock_at", "due_at", "lock_at"):
            x = v.get(k)
            if x and cstart and cend and not (cstart <= x <= cend) and file != "course_settings/course_settings.xml":
                errors.append(f"{o} {k} {x} is outside the course dates {cstart.date()}..{cend.date()}")

    # ---- 3. text files: exact expected sequence -------------------------------
    expected = collections.defaultdict(list)
    for c in applied["changes"]:
        m = re.match(r"^(.*)#\d+$", c["id"])
        if m:
            expected[m.group(1)].append(c)
    old_rx = term_label_regex(inv["old_season"], inv["old_year"])
    changed_labels = {k for k, v in ctx.label_map.items() if k != v}

    kept_pdf_ids = {x["file_id"] for x in plan["pdfs"] if (x["decision"] or {}).get("action") == "keep"}

    def rescan(path, fid, is_pdf=False):
        found = []
        kept = fid in kept_pdf_ids  # instructor chose to leave it; reported as a warning below

        def fn(text, unit):
            for h in find_dates(text):
                found.append(h)
            if changed_labels and not kept:
                for m in old_rx.finditer(text):
                    if m.group(0) in changed_labels:
                        errors.append(f"{fid}: old term label '{m.group(0)}' is still present")
            return []
        textio.process_any(path, None, fn, fid)
        for h in found:
            dd, _, cat = resolve_hit(h, new_win, new_yl)
            if dd and cat == "course" and weekday_mismatch(h, dd) and not kept:
                errors.append(f"{fid}: '{h.text}' has the wrong weekday for {dd}")
        return found

    norm = lambda s: " ".join(s.split())  # noqa: E731
    checked_pdfs = set()
    for p in sorted(tmp.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in textio.SUPPORTED:
            continue
        rel = str(p.relative_to(tmp))
        orig_rel = next((a for a, b in applied["renamed"] if b == rel), rel)
        fid = f"pkg:{orig_rel}"
        found = rescan(p, fid, p.suffix == ".pdf")
        exp = [c for c in expected.get(fid, [])]
        if p.suffix.lower() == ".pdf":
            entry = next((x for x in plan["pdfs"] if x["file_id"] == fid), None)
            if entry is None:
                continue  # PDF that needed no change: its dates were already checked as citations
            status = next((r["status"] for r in applied["rendered"] if r["pdf"] == entry["name"]), None)
            if status is None:
                errors.append(f"{p.name}: needed an update but apply recorded no result for it")
                continue
            checked_pdfs.add(fid)
            if status.startswith("rendered") or status.startswith("provided"):
                want = collections.Counter(norm(c["new"]) for c in exp)
                got = collections.Counter(norm(h.text) for h in found)
                if want != got:
                    errors.append(f"{p.name}: dates in rendered PDF differ from plan. "
                                  f"missing {sorted((want - got).elements())}, unexpected {sorted((got - want).elements())}")
                o_pages = textio.pdf_pages(orig / orig_rel)
                n_pages = textio.pdf_pages(p)
                if o_pages != n_pages:
                    warns.append(f"{p.name}: page count changed {o_pages} -> {n_pages} (layout check needed)")
            else:
                warns.append(f"{p.name}: {status}; it still shows the old dates/labels")
            continue
        got = [norm(h.text) for h in found]
        want = [norm(c["new"]) for c in exp]
        if got != want:
            errors.append(f"{fid}: dates read {got}, plan says {want}")

    for entry in plan["pdfs"]:
        if entry["file_id"] not in checked_pdfs:
            errors.append(f"{entry['name']}: needed an update but was not found in the new package")

    for s in inv["sources"]:
        rel = Path(s["path"]).relative_to(s["source_root"])
        cand = [out / "sources" / rel, out / "sources" / rel.with_name(ctx.relabel(rel.name))]
        path = next((c for c in cand if c.exists()), None)
        if path is None:
            errors.append(f"updated source missing: {rel}")
            continue
        found = rescan(path, s["file_id"])
        got = [norm(h.text) for h in found]
        want = [norm(c["new"]) for c in expected.get(s["file_id"], [])]
        if got != want:
            errors.append(f"{s['file_id']}: dates read {got}, plan says {want}")
        if path.suffix.lower() == ".xlsx":
            for part, ref, value, is_formula in textio.xlsx_date_cells(path):
                if is_formula:
                    continue
                cid = f"{s['file_id']}@{part}!{ref}"
                c = next((x for x in inv["cell_dates"] if x["id"] == cid), None)
                if c is None:
                    continue
                want_d = ctx.overrides.get(cid)
                if want_d in (None,):
                    want_d = ctx.date_map.get(c["date"], c["date"]) if c["category"] == "course" else c["date"]
                if want_d == "keep":
                    want_d = c["date"]
                if value.date().isoformat() != want_d:
                    errors.append(f"{cid}: cell is {value.date()}, plan says {want_d}")
            if plan["formula_cells"]:
                infos.append(f"{rel}: formula date cells recalculate when opened in Excel/Sheets")

    if plan["rename"]["decision"] == "yes":
        for n in names:
            if n.startswith("web_resources/") and old_rx.search(n) and any(t in n for t in changed_labels):
                errors.append(f"file name still has the old label: {n}")
    elif plan["rename"]["candidates"]:
        infos.append("File names keep the old label (instructor chose rename=no).")

    for g in plan["groups"]:
        if (g["decision"] or {}).get("via", "").endswith("(accepted recommendation)"):
            infos.append(f"{g['id']} used the recommended option")

    report = ["# Validation report", "", f"Package: {pkg_zip}", ""]
    report.append(f"Errors: {len(errors)}  Warnings: {len(warns)}")
    report.append("")
    report += [f"- ERROR: {e}" for e in errors]
    report += [f"- WARNING: {w}" for w in warns]
    report += [f"- note: {i}" for i in infos]
    if not errors:
        report.append("")
        report.append("All checks passed. Import with 'Adjust events and due dates' unchecked, "
                      "then spot-check the Canvas calendar in a sandbox or unpublished course first.")
    txt = "\n".join(report) + "\n"
    (out / "validation_report.md").write_text(txt, encoding="utf-8")
    print(txt)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
