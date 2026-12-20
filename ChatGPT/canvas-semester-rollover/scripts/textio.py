"""One traversal per file format, shared by inventory, apply and validate.

Every processor walks text "units" in a fixed order and calls
    fn(text, unit_label) -> list[(start, end, replacement)]
Returning [] means "no change". When `out_path` is None the file is only read.
Because the traversal is identical in all three scripts, the n-th date found
in a file during inventory is the n-th date rewritten during apply.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from lxml import etree

from common import ISO_DT_RE

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".tex", ".rtf"}
OOXML_EXT = {".docx", ".pptx", ".xlsx"}
HTML_EXT = {".html", ".htm"}


def apply_spans(text: str, spans) -> str:
    for s, e, r in sorted(spans, key=lambda x: x[0], reverse=True):
        text = text[:s] + r + text[e:]
    return text


def apply_spans_to_nodes(texts: list[str], spans) -> list[str]:
    """Apply spans (in joined-text coordinates) across a list of run texts."""
    texts = list(texts)
    joined = "".join(texts)
    for s, e, r in sorted(spans, key=lambda x: x[0], reverse=True):
        # Only touch the characters that really change, so formatting that
        # covers an unchanged weekday or year stays where it was.
        o = joined[s:e]
        k = 0
        while k < min(len(o), len(r)) and o[k] == r[k]:
            k += 1
        s, o, r = s + k, o[k:], r[k:]
        k = 0
        while k < min(len(o), len(r)) and o[-1 - k] == r[-1 - k]:
            k += 1
        if k:
            e, o, r = e - k, o[:-k], r[:-k]
        if s == e and not r:
            continue
        pos = 0
        first = True
        for i, t in enumerate(texts):
            a, b = pos, pos + len(t)
            pos = b
            if b <= s and not (s == e == b):
                continue
            if a >= e and not first:
                break
            ls, le = max(s, a) - a, min(e, b) - a
            if first:
                texts[i] = t[:ls] + r + t[le:]
                first = False
                if e <= b:
                    break
            else:
                texts[i] = t[le:]
    return texts


# ---------------------------------------------------------------- HTML text
_TAG_SPLIT = re.compile(r"(<!--.*?-->|<[^>]*>)", re.DOTALL)


INLINE_TAGS = {"a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "font", "i", "kbd",
               "mark", "q", "s", "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr"}
_TAG_NAME = re.compile(r"<\s*/?\s*([A-Za-z][A-Za-z0-9:-]*)")


def _is_inline(tag: str) -> bool:
    if tag.startswith("<!--"):
        return True
    m = _TAG_NAME.match(tag)
    return bool(m) and m.group(1).lower() in INLINE_TAGS


def process_html_string(s: str, fn, unit: str, include_attrs_fn=None) -> str:
    """Text separated only by inline tags (<strong>, <span>, ...) is scanned as
    one piece, so "<b>Friday</b>, Oct. 9" is seen as one date. Block tags
    (<p>, <li>, <td>, <br>, ...) end a piece."""
    parts = _TAG_SPLIT.split(s)
    skip = False
    groups, cur = [], []
    for i, part in enumerate(parts):
        if i % 2 == 1:  # tag
            low = part.lower()
            if low.startswith("<script") or low.startswith("<style"):
                skip = True
            elif low.startswith("</script") or low.startswith("</style"):
                skip = False
            if include_attrs_fn is not None and not part.startswith("<!--"):
                parts[i] = include_attrs_fn(part)
            if skip or not _is_inline(part):
                if cur:
                    groups.append(cur)
                cur = []
            continue
        if skip or part == "":
            continue
        cur.append(i)
    if cur:
        groups.append(cur)

    for idxs in groups:
        plains = [parts[i].replace("&nbsp;", "\u00a0").replace("&#160;", "\u00a0") for i in idxs]
        joined = "".join(plains)
        if not joined.strip():
            continue
        spans = fn(joined, unit)
        if spans:
            news = apply_spans_to_nodes(plains, spans)
            for i, old_p, new_p in zip(idxs, plains, news):
                if new_p != old_p:
                    parts[i] = new_p.replace("\u00a0", "&nbsp;")
    return "".join(parts)


def html_visible_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]*>", "", s)
    return html.unescape(s.replace("&nbsp;", " "))


def process_html_file(path: Path, out_path: Path | None, fn, unit: str, attr_fn=None):
    raw = path.read_text(encoding="utf-8")
    new = process_html_string(raw, fn, unit, attr_fn)
    if out_path is not None and new != raw:
        out_path.write_text(new, encoding="utf-8")
    return new != raw


# ------------------------------------------------------------ Canvas XML
def xml_parse(path: Path):
    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=True)
    return etree.parse(str(path), parser)


def xml_write(tree, path: Path):
    data = etree.tostring(tree, xml_declaration=True, encoding="UTF-8")
    data = data.replace(b"<?xml version='1.0' encoding='UTF-8'?>", b'<?xml version="1.0" encoding="UTF-8"?>', 1)
    path.write_bytes(data if data.endswith(b"\n") else data + b"\n")


def local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def iter_xml_text_elements(tree):
    """Elements whose text is free text (not an ISO date, not JSON config)."""
    for el in tree.iter():
        if not isinstance(el.tag, str) or el.text is None or not el.text.strip():
            continue
        if ISO_DT_RE.match(el.text.strip()):
            continue
        if local(el.tag) in {"tab_configuration", "identifierref", "identifier", "root_account_uuid",
                              "link_settings_json", "lockdown_browser_settings"}:
            continue
        yield el


def process_xml_file(path: Path, out_path: Path | None, fn, unit: str, attr_fn=None, tree=None):
    tree = tree if tree is not None else xml_parse(path)
    changed = False
    for el in iter_xml_text_elements(tree):
        txt = el.text
        label = f"{unit}::{tree.getelementpath(el)}"
        if "<" in txt and ">" in txt:
            new = process_html_string(txt, fn, label, attr_fn)
        else:
            spans = fn(txt, label)
            new = apply_spans(txt, spans) if spans else txt
        if new != txt:
            el.text = new
            changed = True
    if attr_fn is not None:
        for el in tree.iter():
            if not isinstance(el.tag, str):
                continue
            for k in ("href",):
                v = el.get(k)
                if v:
                    nv = attr_fn(v)
                    if nv != v:
                        el.set(k, nv)
                        changed = True
    if out_path is not None and changed:
        xml_write(tree, out_path)
    return changed


# ---------------------------------------------------------------- OOXML
def _ooxml_parts(names, ext):
    if ext == ".docx":
        pats = [r"word/document\.xml", r"word/header\d*\.xml", r"word/footer\d*\.xml",
                r"word/footnotes\.xml", r"word/endnotes\.xml"]
    elif ext == ".pptx":
        pats = [r"ppt/slides/slide\d+\.xml", r"ppt/notesSlides/notesSlide\d+\.xml",
                r"ppt/slideLayouts/slideLayout\d+\.xml", r"ppt/slideMasters/slideMaster\d+\.xml"]
    else:
        pats = [r"xl/sharedStrings\.xml", r"xl/worksheets/sheet\d+\.xml"]
    rx = re.compile("^(?:" + "|".join(pats) + ")$")

    def key(n):
        return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", n)]
    return sorted([n for n in names if rx.match(n)], key=key)


def _paragraph_units(root, ext):
    if ext == ".docx":
        p_tag, t_tag = f"{{{W_NS}}}p", f"{{{W_NS}}}t"
        fld = f"{{{W_NS}}}fldSimple"
        for p in root.iter(p_tag):
            # skip auto-updating field results (DATE, etc.): Word recomputes them
            nodes = [t for t in p.iter(t_tag) if next(t.iterancestors(p_tag)) is p
                     and not any(a.tag == fld for a in t.iterancestors())]
            yield nodes
    elif ext == ".pptx":
        p_tag, t_tag = f"{{{A_NS}}}p", f"{{{A_NS}}}t"
        fld = f"{{{A_NS}}}fld"
        for p in root.iter(p_tag):
            # a:fld holds slide numbers and auto dates; PowerPoint refreshes them itself
            yield [t for t in p.iter(t_tag) if t.getparent().tag != fld]
    else:
        si_tag, t_tag, r_tag = f"{{{S_NS}}}si", f"{{{S_NS}}}t", f"{{{S_NS}}}r"
        is_tag = f"{{{S_NS}}}is"
        for si in list(root.iter(si_tag)) + list(root.iter(is_tag)):
            nodes = [c for c in si if c.tag == t_tag]
            for r in si:
                if r.tag == r_tag:
                    nodes += [c for c in r if c.tag == t_tag]
            yield nodes


def xlsx_date_cells(path: Path):
    """[(sheet_part, cell_ref, datetime, is_formula)] in stable order."""
    import openpyxl
    out = []
    wb = openpyxl.load_workbook(str(path), data_only=False)
    wbv = openpyxl.load_workbook(str(path), data_only=True)
    with zipfile.ZipFile(path) as z:
        rels = etree.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        wbx = etree.fromstring(z.read("xl/workbook.xml"))
    rid_to_target = {r.get("Id"): r.get("Target") for r in rels}
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    for sh in wbx.iter(f"{{{S_NS}}}sheet"):
        target = rid_to_target[sh.get(f"{{{R}}}id")].lstrip("/")
        part = target if target.startswith("xl/") else "xl/" + target
        ws, wsv = wb[sh.get("name")], wbv[sh.get("name")]
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f":
                    v = wsv[c.coordinate].value
                    if hasattr(v, "year"):
                        out.append((part, c.coordinate, v, True))
                elif c.is_date and c.value is not None:
                    out.append((part, c.coordinate, c.value, False))
    return out


def process_ooxml(path: Path, out_path: Path | None, fn, unit: str, date_cell_fn=None):
    ext = path.suffix.lower()
    changed_parts = {}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for part in _ooxml_parts(names, ext):
            root = etree.fromstring(z.read(part))
            dirty = False
            for idx, nodes in enumerate(_paragraph_units(root, ext)):
                if not nodes:
                    continue
                texts = [n.text or "" for n in nodes]
                joined = "".join(texts)
                if not joined.strip():
                    continue
                spans = fn(joined, f"{unit}::{part}")
                if spans:
                    new_texts = apply_spans_to_nodes(texts, spans)
                    for n, t in zip(nodes, new_texts):
                        if t != (n.text or ""):
                            n.text = t
                            if ext == ".docx":
                                n.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    dirty = True
            if dirty:
                changed_parts[part] = root
        if ext == ".xlsx" and date_cell_fn is not None:
            for part, ref, value, is_formula in xlsx_date_cells(path):
                delta = date_cell_fn(part, ref, value, is_formula)
                if not delta:
                    continue
                root = changed_parts.get(part)
                if root is None:
                    root = etree.fromstring(z.read(part))
                c = root.find(f".//{{{S_NS}}}c[@r='{ref}']")
                v = c.find(f"{{{S_NS}}}v")
                num = float(v.text) + delta
                v.text = str(int(num)) if num.is_integer() else repr(num)
                changed_parts[part] = root
        if ext == ".xlsx" and changed_parts and out_path is not None:
            wbroot = etree.fromstring(z.read("xl/workbook.xml"))
            calc = wbroot.find(f"{{{S_NS}}}calcPr")
            if calc is None:
                calc = etree.SubElement(wbroot, f"{{{S_NS}}}calcPr")
            calc.set("fullCalcOnLoad", "1")
            changed_parts["xl/workbook.xml"] = wbroot
        if out_path is not None and changed_parts:
            tmp = Path(str(out_path) + ".tmp")
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
                for info in z.infolist():
                    if info.filename in changed_parts:
                        data = etree.tostring(changed_parts[info.filename], xml_declaration=True,
                                              encoding="UTF-8", standalone=True)
                        zo.writestr(info, data)
                    else:
                        zo.writestr(info, z.read(info.filename))
            shutil.move(tmp, out_path)
    return bool(changed_parts)


# ---------------------------------------------------------------- plain
def read_text_file(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"cannot decode {path}")


def process_text_file(path: Path, out_path: Path | None, fn, unit: str):
    text, enc = read_text_file(path)
    spans = fn(text, unit)
    if spans and out_path is not None:
        out_path.write_text(apply_spans(text, spans), encoding="utf-8" if enc.startswith("utf") else enc)
    return bool(spans)


def pdf_text(path: Path) -> str:
    res = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True)
    if res.returncode != 0:
        raise ValueError(f"PDF text extraction failed for {path.name}")
    return res.stdout


def pdf_pages(path: Path) -> int:
    res = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
    m = re.search(r"^Pages:\s+(\d+)", res.stdout, re.M)
    return int(m.group(1)) if m else -1


def process_any(path: Path, out_path: Path | None, fn, unit: str, attr_fn=None, date_cell_fn=None):
    """Dispatch by extension. PDFs are read-only here (fn sees their text)."""
    ext = path.suffix.lower()
    if ext == ".xml" or ext == ".qti":
        return process_xml_file(path, out_path, fn, unit, attr_fn)
    if ext in HTML_EXT:
        return process_html_file(path, out_path, fn, unit, attr_fn)
    if ext in OOXML_EXT:
        return process_ooxml(path, out_path, fn, unit, date_cell_fn)
    if ext in TEXT_EXT:
        return process_text_file(path, out_path, fn, unit)
    if ext == ".pdf":
        fn(pdf_text(path), unit)
        return False
    return False


SUPPORTED = {".xml", ".qti"} | HTML_EXT | OOXML_EXT | TEXT_EXT | {".pdf"}


def collect_text(path: Path) -> str:
    """All text a processor would see, joined. Used for version checks."""
    chunks = []

    def fn(text, unit):
        chunks.append(text)
        return []
    process_any(path, None, fn, "collect")
    return "\n".join(chunks)


def word_overlap(source_text: str, pdf_text_: str) -> float:
    """Share of the PDF's distinct words that also occur in the source."""
    tok = lambda s: set(w.lower() for w in re.findall(r"[A-Za-z]{4,}", s))
    a, b = tok(source_text), tok(pdf_text_)
    return round(len(a & b) / len(b), 3) if b else 1.0
