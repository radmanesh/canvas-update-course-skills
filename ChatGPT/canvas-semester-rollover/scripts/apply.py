#!/usr/bin/env python3
"""Step 4: write the new course package. Refuses to run with open decisions.

Usage:
  python apply.py --work WORKDIR --out OUTDIR [--render libreoffice|none]

Produces:
  OUTDIR/<new name>.imscc       the course to import into Canvas
  OUTDIR/sources/               updated Word/PowerPoint/Excel/text sources
  OUTDIR/package/               unpacked copy of the new course (for inspection)
  OUTDIR/applied_log.json       every single change
  OUTDIR/changes.md             before/after summary for the instructor
Then runs validate.py automatically.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from common import (d, dump_json, fmt_day, load_json, local_to_canvas_utc, map_term_label,  # noqa: E402
                    parse_canvas_value, resolve_hit, term_label_regex, term_window, weekday_mismatch)
from decide import parse_time, status  # noqa: E402
from inventory import scan_text  # noqa: E402
import textio  # noqa: E402


class Abort(Exception):
    pass


class Context:
    def __init__(self, plan, inv):
        self.plan, self.inv = plan, inv
        self.old, self.new = plan["old_term"], plan["new_term"]
        self.season, self.year = inv["old_season"], inv["old_year"]
        self.tz = ZoneInfo(plan["timezone"])
        self.old_win, self.old_yl = term_window(self.old, 45), term_window(self.old, 14)
        self.date_map, self.range_map, self.amb_map = {}, {}, {}
        self.group_of = {}
        for g in plan["groups"]:
            dec = g["decision"] or {"action": "keep", "via": "only in PDFs kept unchanged"}
            if g["kind"] == "date":
                self.date_map[g["old"]] = dec["date"] if dec["action"] == "set" else g["old"]
                self.group_of[g["old"]] = g
            elif g["kind"] == "range":
                self.range_map[(g["old"], g["old_end"])] = (
                    (dec["date"], dec["end"]) if dec["action"] == "set" else (g["old"], g["old_end"]))
            else:
                self.amb_map[g["key"]] = dec
        self.label_map = {}
        for lab in plan["labels"]:
            dec = lab["decision"]
            self.label_map[lab["old"]] = lab["old"] if dec["action"] == "keep" else dec["text"]
        self.rename = plan["rename"]["decision"] == "yes"
        self.inv_occ = {o["id"]: o for o in inv["occurrences"]}
        self.inv_cells = {c["id"]: c for c in inv["cell_dates"]}
        self.overrides = plan["occurrence_overrides"]
        self.log = []
        self.rx = term_label_regex(self.season, self.year)

    # ---- label helpers -----------------------------------------------------
    def relabel(self, s: str) -> str:
        return self.rx.sub(lambda m: self.label_map.get(m.group(0), m.group(0)), s)

    def attr_fn(self, tag_or_value: str) -> str:
        """Rename references (href) when files are renamed."""
        if not self.rename:
            return tag_or_value

        def fix(v):
            out = self.relabel(v)
            for old, new in self.label_map.items():
                out = out.replace(quote(old), quote(new))
            return out
        if tag_or_value.startswith("<"):
            return re.sub(r'(href=")([^"]*)(")', lambda m: m.group(1) + fix(m.group(2)) + m.group(3), tag_or_value)
        return fix(tag_or_value)

    # ---- text callback -------------------------------------------------------
    def new_text_for(self, h, oid):
        ov = self.overrides.get(oid)
        dd, end, cat = resolve_hit(h, self.old_win, self.old_yl)
        if ov == "keep":
            return None, "override keep"
        if ov:
            if ".." in ov:
                a, b = ov.split("..")
                return h.format(d(a), d(b)), "override"
            return h.format(d(ov)), "override"
        if cat in ("citation", "invalid"):
            return None, cat
        if cat == "ambiguous":
            dec = self.amb_map.get(f"ambiguous:{h.month:02d}-{h.day:02d}")
            if dec is None:
                raise Abort(f"{oid}: ambiguous date {h.text!r} has no decision")
            if dec["action"] == "keep":
                return None, "ambiguous keep"
            return h.format(d(dec["date"])), "ambiguous set"
        if end:
            key = (dd.isoformat(), end.isoformat())
            if key not in self.range_map:
                raise Abort(f"{oid}: range {h.text!r} not in plan")
            ns, ne = self.range_map[key]
            if (ns, ne) == key:
                return None, "range keep"
            return h.format(d(ns), d(ne)), "range"
        key = dd.isoformat()
        if key not in self.date_map:
            raise Abort(f"{oid}: {h.text!r} ({key}) is not in the plan. Rerun inventory and propose.")
        new = d(self.date_map[key])
        if new == dd and not weekday_mismatch(h, dd):
            return None, "keep"
        return h.format(new), "date"

    def make_fn(self, file_id, pdf=False):
        counter = {"n": 0}
        base_log = self.log

        class _Log(list):
            def append(self_, item):
                if pdf:
                    item["pdf_expected"] = True
                base_log.append(item)
        extras = [r for r in self.plan["extra_replacements"] if r["scope"] in ("*", file_id)]
        log = _Log()

        def fn(text, unit):
            dates, labs = scan_text(text, self.season, self.year)
            spans = []
            for h in dates:
                oid = f"{file_id}#{counter['n']}"
                counter["n"] += 1
                exp = self.inv_occ.get(oid)
                if exp is None or exp["text"] != h.text:
                    raise Abort(f"{oid}: found {h.text!r}, inventory had "
                                f"{exp['text'] if exp else None!r}. The file changed; rerun inventory.")
                new, why = self.new_text_for(h, oid)
                if new is not None and new != h.text:
                    spans.append((h.start, h.end, new))
                log.append({"id": oid, "unit": unit, "old": h.text, "new": new if new else h.text,
                                 "why": why})
            for s, e, tok in labs:
                new = self.label_map.get(tok, tok)
                if new != tok:
                    spans.append((s, e, new))
                    log.append({"id": f"{file_id}@label", "unit": unit, "old": tok, "new": new, "why": "label"})
            for r in extras:
                for m in re.finditer(re.escape(r["find"]), text):
                    if all(m.end() <= s or m.start() >= e for s, e, _ in spans):
                        spans.append((m.start(), m.end(), r["replace"]))
                        log.append({"id": f"{file_id}@replace", "unit": unit, "old": r["find"],
                                         "new": r["replace"], "why": "text replacement"})
            return spans
        return fn

    def cell_fn(self, file_id):
        def f(part, ref, value, is_formula):
            if is_formula:
                return 0
            cid = f"{file_id}@{part}!{ref}"
            c = self.inv_cells.get(cid)
            old = value.date() if hasattr(value, "date") else value
            if c is None or c["date"] != old.isoformat():
                raise Abort(f"{cid}: spreadsheet cell changed since inventory")
            ov = self.overrides.get(cid)
            if ov == "keep" or (c["category"] != "course" and not ov):
                return 0
            new = d(ov) if ov else d(self.date_map[old.isoformat()])
            delta = (new - old).days
            if delta:
                self.log.append({"id": cid, "unit": part, "old": old.isoformat(), "new": new.isoformat(),
                                 "why": "cell date"})
            return delta
        return f


def canvas_new_value(ctx, f):
    g = ctx.group_of[f["local_date"]]
    dec = g["decision"]
    new_day = d(dec["date"]) if dec["action"] == "set" else d(f["local_date"])
    if f["kind"] == "date":
        return new_day.isoformat()
    t = ctx.plan["time_changes"].get(g["id"]) \
        or ctx.plan["time_changes"].get("*", {}).get(f["local_time"]) or f["local_time"]
    if new_day == d(f["local_date"]) and t == f["local_time"]:
        return f["value"]
    stamp = local_to_canvas_utc(new_day, parse_time(t), ctx.tz)
    original = f["value"]
    fraction = re.search(r"\.\d+", original)
    if fraction and t == f["local_time"]:
        stamp += fraction.group()
    if original.endswith("Z"):
        return stamp + "Z"
    if re.search(r"[+-]\d{2}:?\d{2}$", original):
        return stamp + "+00:00"
    return stamp


OFFICE_RENDER = {".docx", ".doc", ".odt", ".rtf", ".txt", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods"}
RENDERABLE = OFFICE_RENDER | {".tex", ".md"}


def _run(cmd, cwd=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=cwd)
    except FileNotFoundError:
        raise Abort(f"{cmd[0]} is not installed, cannot render. Install it or ask the instructor for the PDF.")


def render_pdf(src: Path, dest: Path, original: Path | None = None):
    """Render an updated source to PDF. LaTeX compiles inside a copy of the
    ORIGINAL source folder so \\input files and images resolve."""
    ext = src.suffix.lower()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if ext in OFFICE_RENDER:
            prof = tmp / "profile"
            res = _run(["soffice", f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "pdf",
                        "--outdir", str(tmp), str(src)])
            out = tmp / (src.stem + ".pdf")
        elif ext == ".tex":
            build = tmp / "build"
            shutil.copytree((original or src).parent, build)
            shutil.copyfile(src, build / src.name)
            res = _run(["latexmk", "-norc", "-pdf", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", src.name], cwd=build)
            out = build / (src.stem + ".pdf")
        elif ext == ".md":
            out = tmp / (src.stem + ".pdf")
            res = _run(["pandoc", str(src), "-o", str(out)], cwd=str((original or src).parent))
        else:
            raise Abort(f"no renderer for {src.name}; ask the instructor for the PDF (pdf:<id>=file:<path>)")
        if res.returncode != 0 or not out.exists():
            tail = (res.stderr.strip() or res.stdout.strip())[-800:]
            raise Abort(f"could not render {src.name}: {tail}")
        shutil.copyfile(out, dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--render", choices=["libreoffice", "none"], default="libreoffice")
    ap.add_argument("--skip-validate", action="store_true")
    args = ap.parse_args()

    work = Path(args.work)
    plan = load_json(work / "plan.json")
    inv = load_json(plan["inventory"])
    problems, warnings = status(plan)
    if problems:
        print("Refusing to apply. Open items:")
        for p in problems:
            print("  -", p)
        sys.exit(2)
    ctx = Context(plan, inv)

    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        sys.exit("Output directory is not empty. Choose a new directory.")
    if out.is_relative_to(Path(inv["original"])):
        sys.exit("Keep output outside the original course.")
    pkg = out / "package"
    shutil.copytree(inv["original"], pkg)
    src_out = out / "sources"
    src_out.mkdir(parents=True)

    try:
        # 1. Canvas XML: date fields + free text on the same tree
        fields_by_file = {}
        for f in inv["canvas_fields"]:
            if f["category"] != "export_metadata":
                fields_by_file.setdefault(f["file"], []).append(f)
        for p in sorted(pkg.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in textio.SUPPORTED:
                continue
            rel = str(p.relative_to(pkg))
            fid = f"pkg:{rel}"
            if p.suffix.lower() in (".xml", ".qti"):
                tree = textio.xml_parse(p)
                changed = False
                for f in fields_by_file.get(rel, []):
                    el = tree.getroot().find(f["path"]) if f["path"] != "." else tree.getroot()
                    if el is None or (el.text or "").strip() != f["value"]:
                        raise Abort(f"{f['id']}: expected {f['value']!r}, found {el.text if el is not None else None!r}")
                    nv = canvas_new_value(ctx, f)
                    if nv != f["value"]:
                        el.text = nv
                        changed = True
                        ctx.log.append({"id": f["id"], "unit": f["owner"], "field": f["field"],
                                        "old": f["value"], "new": nv, "why": "canvas field"})
                for fill in plan.get("canvas_fills", []):
                    if fill["file"] != rel:
                        continue
                    el = tree.getroot().find(fill["path"])
                    if el is None or (el.text or "").strip():
                        raise Abort(f"cannot fill {fill['owner']} {fill['field']}: element missing or not empty")
                    el.text = fill["value"]
                    changed = True
                    ctx.log.append({"id": f"pkg:{rel}::{fill['path']}", "unit": fill["owner"], "field": fill["field"],
                                    "old": "", "new": fill["value"], "why": "filled empty canvas field"})
                changed |= textio.process_xml_file(p, None, ctx.make_fn(fid), fid, ctx.attr_fn, tree=tree)
                if changed:
                    textio.xml_write(tree, p)
            elif p.suffix.lower() == ".pdf":
                textio.process_any(p, None, ctx.make_fn(fid, pdf=True), fid)  # expected text after render
            else:
                textio.process_any(p, p, ctx.make_fn(fid), fid, ctx.attr_fn, ctx.cell_fn(fid))

        # 2. Sources
        src_paths, src_orig = {}, {}
        for s in inv["sources"]:
            sp = Path(s["path"])
            rel = sp.relative_to(s["source_root"])
            dest = src_out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dest)
            textio.process_any(dest, dest, ctx.make_fn(s["file_id"]), s["file_id"], None, ctx.cell_fn(s["file_id"]))
            src_paths[s["file_id"]] = dest
            src_orig[s["file_id"]] = sp

        # 3. PDFs
        rendered = []
        for pdf in plan["pdfs"]:
            dec = pdf["decision"]
            target = pkg / pdf["file_id"][4:]
            if dec["action"] == "render":
                if args.render == "none":
                    rendered.append({"pdf": pdf["name"], "status": "NOT RENDERED (--render none)",
                                     "source": dec["source"]})
                    continue
                render_pdf(src_paths[dec["source"]], target, src_orig[dec["source"]])
                rendered.append({"pdf": pdf["name"], "status": "rendered", "source": dec["source"]})
            elif dec["action"] == "provided":
                shutil.copyfile(dec["path"], target)
                rendered.append({"pdf": pdf["name"], "status": "provided by instructor", "source": dec["path"]})
            else:
                rendered.append({"pdf": pdf["name"], "status": "kept unchanged (instructor decision)"})

        # 4. Renames (after rendering, so the rendered file moves too)
        renamed = []
        if ctx.rename:
            for rel in plan["rename"]["candidates"]:
                newrel = ctx.relabel(rel)
                if newrel != rel:
                    if (pkg / newrel).exists() or not (pkg / newrel).resolve().is_relative_to(pkg):
                        raise Abort(f"Unsafe or conflicting rename: {newrel}")
                    (pkg / newrel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(pkg / rel, pkg / newrel)
                    renamed.append((rel, newrel))
            for fid, dest in list(src_paths.items()):
                newname = ctx.relabel(dest.name)
                if newname != dest.name:
                    if dest.with_name(newname).exists():
                        raise Abort(f"Source filename conflict: {newname}")
                    dest.rename(dest.with_name(newname))
                    renamed.append((str(dest.relative_to(out)), str(dest.with_name(newname).relative_to(out))))
    except Abort as e:
        shutil.rmtree(out, ignore_errors=True)
        print("ABORTED, nothing packaged:", e)
        sys.exit(3)

    # 5. Package
    stem = Path(inv["package"]).stem
    new_stem = ctx.rx.sub(lambda m: map_term_label(m.group(0), ctx.season, ctx.year,
                                                    ctx.new["season"], int(ctx.new["year"])), stem)
    if new_stem == stem:
        new_stem = stem + "-rollover"
    pkg_path = out / f"{new_stem}.imscc"
    with zipfile.ZipFile(pkg_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(pkg / "imsmanifest.xml", "imsmanifest.xml")
        for p in sorted(pkg.rglob("*")):
            if p.is_file() and p != pkg / "imsmanifest.xml":
                z.write(p, str(p.relative_to(pkg)))

    result = {"package": str(pkg_path), "rendered": rendered, "renamed": renamed, "changes": ctx.log,
              "warnings": warnings}
    dump_json(result, out / "applied_log.json")
    (out / "changes.md").write_text(changes_md(plan, ctx, result), encoding="utf-8")
    print(f"Wrote {pkg_path}")
    print(f"{sum(1 for c in ctx.log if c['new'] != c['old'])} edits; see {out / 'changes.md'}")
    if not args.skip_validate:
        res = subprocess.run([sys.executable, str(Path(__file__).parent / "validate.py"),
                              "--work", str(work), "--out", str(out)])
        sys.exit(res.returncode)


def changes_md(plan, ctx, result):
    L = [f"# {plan['old_term']['label']} to {plan['new_term']['label']}: what changed", ""]
    L.append("| ID | old | new | used by |")
    L.append("|---|---|---|---|")
    for g in plan["groups"]:
        dec = g["decision"] or {"action": "keep", "via": "only in PDFs kept unchanged"}
        if g["kind"] == "date":
            old = fmt_day(d(g["old"]))
            new = "unchanged" if dec["action"] == "keep" else fmt_day(d(dec["date"]))
        elif g["kind"] == "range":
            old = f"{g['old']} to {g['old_end']}"
            new = "unchanged" if dec["action"] == "keep" else f"{dec['date']} to {dec['end']}"
        else:
            old, new = g["key"], "unchanged" if dec["action"] == "keep" else dec["date"]
        users = sorted({(m.get("owner", "") + " " + m.get("field", "")).strip() if m["source"] == "canvas"
                        else m["file_id"].split(":", 1)[1] for m in g["members"]})
        L.append(f"| {g['id']} | {old} | {new} | {'; '.join(users)} |")
    L.append("")
    if plan["time_changes"]:
        L.append(f"Time changes: {plan['time_changes']}")
    for f in plan.get("canvas_fills", []):
        L.append(f"Filled empty Canvas field: {f['owner']} {f['field']} = {f['local']} (local)")
    L.append("Labels: " + ", ".join(f"'{k}' -> '{v}'" for k, v in ctx.label_map.items()))
    if plan["extra_replacements"]:
        L.append("Text replacements: " + "; ".join(f"'{r['find']}' -> '{r['replace']}' in {r['scope']}"
                                                   for r in plan["extra_replacements"]))
    if result["renamed"]:
        L.append("")
        L.append("Renamed files:")
        L += [f"- {a} -> {b}" for a, b in result["renamed"]]
    L.append("")
    L.append("PDFs:")
    L += [f"- {r['pdf']}: {r['status']}" for r in result["rendered"]]
    L.append("")
    L.append("Import note: import this .imscc with Canvas 'Adjust events and due dates' UNCHECKED. "
             "The dates are already shifted; Canvas would shift them a second time.")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
