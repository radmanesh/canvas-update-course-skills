#!/usr/bin/env python3
"""Step 1: find every date and term label in a Canvas export and its source files.

Usage:
  python inventory.py --package course.imscc --work WORKDIR [--sources DIR ...]
                      [--old-term "Fall 2026"] [--tz America/Chicago]

Writes WORKDIR/inventory.json and WORKDIR/inventory.md. Changes nothing.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import difflib
import shutil
import sys
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from common import (RAILS_TZ, dump_json, find_dates, find_term_labels, norm_stem,  # noqa: E402
                    parse_canvas_value, provisional_window, resolve_hit, season_from_title,
                    term_label_regex, weekday_mismatch, ISO_DT_RE)
import textio  # noqa: E402

FINAL_CUES = ("final exam", "final examination", "finals")
DATE_FIELD_HINT = ("_at", "_date", "dateTime")


def scan_text(text, season, year):
    """Dates first, then labels that do not overlap a date."""
    dates = find_dates(text)
    labels = []
    if season:
        for s, e, tok in find_term_labels(text, season, year):
            if all(e <= h.start or s >= h.end for h in dates):
                labels.append((s, e, tok))
    return dates, labels


def owner_title(el):
    for anc in [el] + list(el.iterancestors()):
        for ch in anc:
            if isinstance(ch.tag, str) and textio.local(ch.tag) == "title" and ch.text:
                return ch.text.strip()
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--sources", nargs="*", default=[])
    ap.add_argument("--old-term", help='e.g. "Fall 2026" if the course title does not say')
    ap.add_argument("--tz", help="IANA zone, overrides time_zone_edited")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    orig = work / "original"
    if orig.exists():
        sys.exit("Choose a fresh work directory. The existing inventory was preserved.")
    orig.mkdir(parents=True)
    with zipfile.ZipFile(args.package) as z:
        names = set()
        for member in z.infolist():
            path = Path(member.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in member.filename or path in names:
                sys.exit(f"Unsafe or duplicate archive entry: {member.filename}")
            names.add(path)
        if sum(m.file_size for m in z.infolist()) * 2 > shutil.disk_usage(work).free:
            sys.exit("Insufficient space for extraction and a working copy.")
        bad = z.testzip()
        if bad:
            sys.exit(f"corrupt member in package: {bad}")
        z.extractall(orig)
    if not (orig / "imsmanifest.xml").exists():
        sys.exit("imsmanifest.xml missing: this is not a Canvas/Common Cartridge export")

    warnings: list[str] = []
    xml_files = sorted(p for p in orig.rglob("*") if p.suffix.lower() in (".xml", ".qti"))
    trees = {p: textio.xml_parse(p) for p in xml_files}

    # ---- course title, term, timezone -------------------------------------
    title = ""
    cs = orig / "course_settings" / "course_settings.xml"
    if cs in trees:
        for el in trees[cs].getroot():
            if isinstance(el.tag, str) and textio.local(el.tag) == "title":
                title = (el.text or "").strip()
    season, year = season_from_title(args.old_term or title)
    if not season:
        warnings.append("Could not read the old term from the course title; pass --old-term.")

    tz_names = collections.Counter()
    for tree in trees.values():
        for el in tree.iter():
            if isinstance(el.tag, str) and textio.local(el.tag) == "time_zone_edited" and el.text:
                tz_names[el.text.strip()] += 1
    if args.tz:
        tzname, tz_source = args.tz, "command line"
    elif tz_names:
        rails = tz_names.most_common(1)[0][0]
        tzname = RAILS_TZ.get(rails)
        tz_source = f"time_zone_edited = {rails!r} ({sum(tz_names.values())} items)"
        if len(tz_names) > 1:
            warnings.append(f"Items were edited in several time zones: {dict(tz_names)}")
        if not tzname:
            sys.exit(f"Unknown Canvas time zone {rails!r}; pass --tz with an IANA name")
    else:
        sys.exit("No time_zone_edited found; ask the instructor and pass --tz")
    tz = ZoneInfo(tzname)

    # ---- Canvas date fields ------------------------------------------------
    canvas_fields = []
    assignments = []
    for p, tree in trees.items():
        rel = str(p.relative_to(orig))
        root = tree.getroot()
        if textio.local(root.tag) == "assignment":
            fields = {textio.local(c.tag): (c.text or "").strip() for c in root if isinstance(c.tag, str)}
            ov = [c for c in root if isinstance(c.tag, str) and textio.local(c.tag) == "assignment_overrides"]
            assignments.append({"file": rel, "title": fields.get("title", ""),
                                "has_overrides": bool(ov and len([x for x in ov[0] if isinstance(x.tag, str)])),
                                "due_at": fields.get("due_at") or None,
                                "only_visible_to_overrides": fields.get("only_visible_to_overrides")})
        for el in tree.iter():
            if not isinstance(el.tag, str) or not el.text or not ISO_DT_RE.match(el.text.strip()):
                continue
            tag = textio.local(el.tag)
            value = el.text.strip()
            kind, parsed = parse_canvas_value(value)
            if kind == "datetime":
                loc = parsed.astimezone(tz)
                local_date, local_time = loc.date(), loc.time().replace(tzinfo=None)
            else:
                local_date, local_time = parsed, None
            if rel == "imsmanifest.xml":
                cat = "export_metadata"
            elif rel.endswith("course_settings.xml") and tag in ("start_at", "conclude_at"):
                cat = "course_setting"
            else:
                cat = "canvas_date"
            canvas_fields.append({
                "id": f"pkg:{rel}::{tree.getelementpath(el)}",
                "file": rel, "path": tree.getelementpath(el), "field": tag,
                "owner": owner_title(el) or rel, "value": value, "kind": kind,
                "local_date": local_date.isoformat(),
                "local_time": local_time.strftime("%H:%M:%S") if local_time else None,
                "category": cat,
            })
        for el in tree.iter():
            if isinstance(el.tag, str) and any(textio.local(el.tag).endswith(h) for h in DATE_FIELD_HINT) \
                    and el.text and el.text.strip() and not ISO_DT_RE.match(el.text.strip()):
                warnings.append(f"{rel}: <{textio.local(el.tag)}> has a non-ISO value {el.text.strip()!r}")

    canvas_dates = [dt.date.fromisoformat(f["local_date"]) for f in canvas_fields
                    if f["category"] != "export_metadata"]
    window = None
    if season:
        base = provisional_window(season, year)
        near = [x for x in canvas_dates if base[0] - dt.timedelta(days=90) <= x <= base[1] + dt.timedelta(days=90)]
        far = sorted({x for x in canvas_dates if x not in near})
        window = provisional_window(season, year, near)
        for x in far:
            owners = sorted({f["owner"] for f in canvas_fields if f["local_date"] == x.isoformat()})
            warnings.append(f"Canvas date {x} ({', '.join(owners)}) is far from the {season} {year} term, "
                            "probably left over from an older copy. Ask the instructor: keep, new date, or delete in Canvas.")

    # ---- free-text occurrences ---------------------------------------------
    occurrences = []
    labels = collections.Counter()
    file_records = []
    split_date_warnings = []

    def scan_file(path: Path, file_id: str, role: str):
        counter = {"n": 0}
        found_here = []

        def fn(text, unit):
            dates, labs = scan_text(text, season, year)
            for h in dates:
                d0, end, cat = resolve_hit(h, window) if window else (None, None, "ambiguous")
                ctx = text[max(0, h.start - 70):h.end + 40].replace("\n", " ")
                pre = text[max(0, h.start - 120):h.start].lower()
                occ = {
                    "id": f"{file_id}#{counter['n']}", "file_id": file_id, "unit": unit,
                    "text": h.text, "kind": h.kind, "month": h.month, "day": h.day,
                    "year": h.year, "day2": h.day2, "weekday": h.weekday,
                    "date": d0.isoformat() if d0 else None,
                    "end": end.isoformat() if end else None,
                    "category": cat, "context": ctx.strip(),
                    "final_exam_cue": any(c in pre for c in FINAL_CUES),
                    "weekday_mismatch_in_original": bool(d0 and weekday_mismatch(h, d0)),
                }
                counter["n"] += 1
                occurrences.append(occ)
                found_here.append(occ)
            for _, _, tok in labs:
                labels[tok] += 1
                found_here.append({"label": tok})
            return []

        try:
            textio.process_any(path, None, fn, file_id,
                               date_cell_fn=lambda part, ref, v, f: (_cell(file_id, part, ref, v, f) and 0))
        except Exception as exc:  # keep going, but make it loud
            warnings.append(f"Could not read {file_id}: {exc}")
        n_dates = sum(1 for x in found_here if "id" in x)
        n_labels = sum(1 for x in found_here if "label" in x)
        rec = {"file_id": file_id, "path": str(path), "role": role, "ext": path.suffix.lower(),
               "dates": n_dates, "labels": n_labels,
               "course_dates": sum(1 for x in found_here if x.get("category") in ("course", "ambiguous"))}
        if path.suffix.lower() in textio.HTML_EXT:
            vis = textio.html_visible_text(path.read_text(encoding="utf-8"))
            if len(find_dates(vis)) > n_dates:
                split_date_warnings.append(file_id)
        file_records.append(rec)
        return rec

    cell_dates = []

    def _cell(file_id, part, ref, value, is_formula):
        dd = value.date() if hasattr(value, "date") else value
        inside = window and window[0] <= dd <= window[1]
        cell_dates.append({"id": f"{file_id}@{part}!{ref}", "file_id": file_id, "part": part, "ref": ref,
                           "date": dd.isoformat(), "formula": is_formula,
                           "category": "course" if inside else "citation"})
        return 0

    for p in sorted(orig.rglob("*")):
        if p.is_file() and p.suffix.lower() in textio.SUPPORTED:
            rel = str(p.relative_to(orig))
            role = "attachment" if rel.startswith("web_resources/") else "canvas"
            if rel == "imsmanifest.xml":
                role = "manifest"
            scan_file(p, f"pkg:{rel}", role)

    # ---- source documents ----------------------------------------------------
    sources = []
    seen = set()
    for sdir in args.sources:
        root = Path(sdir).resolve()
        if not root.is_dir() or work.is_relative_to(root) or root.is_relative_to(work):
            sys.exit("Use a separate, existing source directory outside the work directory.")
        for p in sorted(Path(sdir).resolve().rglob("*")):
            if p.is_file() and p.suffix.lower() in textio.SUPPORTED - {".pdf", ".xml", ".qti"} \
                    and not p.name.startswith("~$"):
                key = p.relative_to(root)
                if p.is_symlink() or key in seen:
                    sys.exit(f"Symlink or duplicate source path: {key}")
                seen.add(key)
                rec = scan_file(p, f"src:{p.relative_to(Path(sdir).resolve())}", "source")
                rec["source_root"] = str(Path(sdir).resolve())
                sources.append(rec)
            elif p.is_file() and p.suffix.lower() == ".pdf":
                warnings.append(f"Source folder contains a PDF ({p.name}); PDFs are outputs, not sources. Ignored.")

    # ---- match attachment PDFs to sources -----------------------------------
    rx = term_label_regex(season, year) if season else None

    def key(name):
        return norm_stem(rx.sub("", name) if rx else name)

    pdfs = []
    src_by_key = {}
    for s in sources:
        src_by_key.setdefault(key(Path(s["path"]).name), []).append(s)
    for rec in file_records:
        if rec["role"] != "attachment" or rec["ext"] != ".pdf":
            continue
        name = Path(rec["path"]).name
        k = key(name)
        exact = src_by_key.get(k, [])
        fuzzy = []
        if not exact:
            for sk, ss in src_by_key.items():
                if difflib.SequenceMatcher(None, k, sk).ratio() >= 0.8:
                    fuzzy += ss
        needs = rec["course_dates"] > 0 or rec["labels"] > 0
        entry = {"file_id": rec["file_id"], "name": name, "needs_update": needs,
                 "course_dates": rec["course_dates"], "labels": rec["labels"],
                 "pages": textio.pdf_pages(Path(rec["path"])),
                 "source": exact[0]["file_id"] if len(exact) == 1 else None,
                 "candidates": [s["file_id"] for s in (exact if len(exact) > 1 else fuzzy)],
                 "status": ""}
        if not needs:
            entry["status"] = "no change needed"
        elif entry["source"]:
            entry["status"] = "source matched"
        elif entry["candidates"]:
            entry["status"] = "confirm source"
        else:
            entry["status"] = "BLOCKED: no source file"
        if entry["source"]:
            keep_cat = ("course", "ambiguous")
            pdf_d = collections.Counter((o["month"], o["day"]) for o in occurrences
                                        if o["file_id"] == rec["file_id"] and o["category"] in keep_cat)
            src_d = collections.Counter((o["month"], o["day"]) for o in occurrences
                                        if o["file_id"] == entry["source"] and o["category"] in keep_cat)
            src_path = next(Path(s["path"]) for s in sources if s["file_id"] == entry["source"])
            entry["word_overlap"] = textio.word_overlap(textio.collect_text(src_path),
                                                        textio.pdf_text(Path(rec["path"])))
            if needs and entry["word_overlap"] < 0.85:
                entry["status"] = "CHECK: source text differs from PDF"
            if pdf_d != src_d:
                entry["mismatch"] = {
                    "only_in_pdf": sorted(f"{m}/{d}" for m, d in (pdf_d - src_d).elements()),
                    "only_in_source": sorted(f"{m}/{d}" for m, d in (src_d - pdf_d).elements())}
        pdfs.append(entry)

    other_attachments = [str(p.relative_to(orig)) for p in sorted((orig / "web_resources").rglob("*"))
                         if p.is_file() and p.suffix.lower() not in textio.SUPPORTED] \
        if (orig / "web_resources").exists() else []

    renames = []
    if rx and (orig / "web_resources").exists():
        for p in sorted((orig / "web_resources").rglob("*")):
            rel = str(p.relative_to(orig))
            if p.is_file() and rx.search(rel):
                renames.append(rel)

    # ---- cross checks ----------------------------------------------------------
    cross = []
    for a in assignments:
        if a["only_visible_to_overrides"] == "true" and not a.get("has_overrides"):
            cross.append(f"Assignment '{a['title']}' is visible only to overrides, but the export has no overrides "
                         "(section or student assignments are tied to the old course). After import it may be visible "
                         "to no one; ask the instructor who should get it and reassign it in Canvas.")
        if not a["due_at"]:
            cross.append(f"Assignment '{a['title']}' has no due date in Canvas"
                         + (" (visible only to overrides)" if a["only_visible_to_overrides"] == "true" else ""))
    canvas_local = {f["local_date"] for f in canvas_fields if f["category"] == "canvas_date"}
    doc_only = collections.defaultdict(list)
    for o in occurrences:
        if o["category"] == "course" and o["date"] and o["date"] not in canvas_local and not o["day2"]:
            doc_only[o["date"]].append(o)
    for day, occs in sorted(doc_only.items()):
        cross.append(f"{day} appears only in documents, e.g. {occs[0]['file_id']}: \"...{occs[0]['context'][:110]}...\"")
    for o in occurrences:
        if o["weekday_mismatch_in_original"]:
            cross.append(f"Pre-existing weekday error in {o['file_id']}: '{o['text']}' is not that weekday")
    for f in split_date_warnings:
        warnings.append(f"{f}: some dates are split across HTML tags and will not be rewritten automatically")
    for a in other_attachments:
        if rx and rx.search(a):
            warnings.append(f"Non-text attachment has a term label in its name: {a}")
    formula_cells = [c for c in cell_dates if c["formula"] and c["category"] == "course"]
    if formula_cells:
        warnings.append(f"{len(formula_cells)} spreadsheet date cells are formulas; they follow their inputs and "
                        "need a recalculation before rendering")

    inv = {
        "package": str(Path(args.package).resolve()), "work": str(work), "original": str(orig),
        "course_title": title, "old_season": season, "old_year": year,
        "timezone": tzname, "timezone_source": tz_source,
        "provisional_window": [window[0].isoformat(), window[1].isoformat()] if window else None,
        "canvas_fields": canvas_fields, "assignments": assignments,
        "occurrences": occurrences, "cell_dates": cell_dates,
        "labels": dict(labels), "files": file_records, "sources": sources, "pdfs": pdfs,
        "rename_candidates": renames, "other_attachments": other_attachments,
        "cross_checks": cross, "warnings": warnings,
    }
    dump_json(inv, work / "inventory.json")
    (work / "inventory.md").write_text(render_md(inv), encoding="utf-8")
    print(render_md(inv))


def render_md(inv):
    L = [f"# Inventory: {inv['course_title']}", "",
         f"- Old term: {inv['old_season']} {inv['old_year']}",
         f"- Time zone: {inv['timezone']} ({inv['timezone_source']})",
         f"- Provisional date window: {inv['provisional_window']}", ""]
    L.append("## Canvas date fields (stored as UTC, shown local)")
    L.append("| owner | field | local date | local time | category |")
    L.append("|---|---|---|---|---|")
    for f in inv["canvas_fields"]:
        wd = dt.date.fromisoformat(f["local_date"]).strftime("%a")
        L.append(f"| {f['owner']} | {f['field']} | {f['local_date']} {wd} | {f['local_time'] or ''} | {f['category']} |")
    L.append("")
    L.append("## Dates found in text")
    L.append("| where | text | resolved | category |")
    L.append("|---|---|---|---|")
    rows = collections.Counter()
    for o in inv["occurrences"]:
        cat = o["category"] + (" (final exam?)" if o["final_exam_cue"] else "")
        rows[(o["file_id"], o["text"], f"{o['date'] or '?'}{'..' + o['end'] if o['end'] else ''}", cat)] += 1
    for (fid, text, res, cat), n in rows.items():
        L.append(f"| {fid} | {text.replace(chr(10), ' ')}{f' (x{n})' if n > 1 else ''} | {res} | {cat} |")
    for c in inv["cell_dates"]:
        L.append(f"| {c['id']} | cell date{' (formula)' if c['formula'] else ''} | {c['date']} | {c['category']} |")
    L.append("")
    L.append("## Term labels: " + (", ".join(f"{k} x{v}" for k, v in inv["labels"].items()) or "none"))
    if inv["rename_candidates"]:
        L.append("Files whose names contain a term label: " + "; ".join(inv["rename_candidates"]))
    L.append("")
    L.append("## Attachment PDFs")
    L.append("| pdf | course dates | labels | status | source |")
    L.append("|---|---|---|---|---|")
    for p in inv["pdfs"]:
        src = p["source"] or (", ".join(p["candidates"]) if p["candidates"] else "")
        ov = f" (word overlap {p['word_overlap']:.0%})" if p.get("word_overlap") is not None else ""
        L.append(f"| {p['name']} | {p['course_dates']} | {p['labels']} | {p['status']} | {src}{ov} |")
        if p.get("mismatch"):
            L.append(f"|  | source and PDF disagree: {p['mismatch']} | | | |")
    L.append("")
    if inv["cross_checks"]:
        L.append("## Cross checks (ask the instructor)")
        L += [f"- {c}" for c in inv["cross_checks"]]
        L.append("")
    if inv["warnings"]:
        L.append("## Warnings")
        L += [f"- {w}" for w in inv["warnings"]]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
