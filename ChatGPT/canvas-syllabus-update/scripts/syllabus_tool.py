#!/usr/bin/env python3
"""syllabus_tool.py: find, convert, edit, render and repack the home-page PDFs inside a Canvas .imscc.

  find     --imscc C.imscc --work W                 unpack, list PDF candidates (syllabus first)
  to-docx  --pdf P.pdf --out S.docx                 pdf2docx + repair + text fidelity check
  replace  --docx S.docx --old TEXT --new TEXT [--count N]   cross-run replace, keeps formatting
  render   --docx S.docx --out P.pdf [--ref ORIG.pdf]         LibreOffice render, pages + word diff
  home     --work W [--page wiki_content/x.html]  show the course Home page and every PDF it links to
  repack   --work W --orig C.imscc --swap OLD_HREF NEW.pdf [NEW_NAME.pdf] [--swap ...] --out OUT.imscc
           swaps PDFs only; fails if anything else (e.g. a .docx) was added or lost
  dates    --work W --tz ZONE --old-start D --new-start D [--new-end D] [--closed D|D..D ...] [--old-closed ...] --out dates.csv
           list every Canvas date (assignments, quizzes/exams, discussions, events, modules) + week-aligned proposal
  apply-dates --work W --tz ZONE --plan dates.csv      write rows whose "approved" column is filled (not blank/keep)
"""
import argparse, difflib, os, re, shutil, subprocess, sys, zipfile, urllib.parse
from lxml import etree

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'w': W}

def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)

def pdf_words(p):
    return re.findall(r'\S+', sh('pdftotext', p, '-').stdout)

def pages(p):
    m = re.search(r'Pages:\s+(\d+)', sh('pdfinfo', p).stdout)
    return int(m.group(1)) if m else -1

def word_diff(a_pdf, b_pdf, limit=40):
    # compare on joined text so "reason.The" vs "reason. The" style joins still show
    a, b = pdf_words(a_pdf), pdf_words(b_pdf)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != 'equal':
            A, B = ' '.join(a[i1:i2]), ' '.join(b[j1:j2])
            norm = lambda s: re.sub(r'\s*\.{3,}\s*', ' ', s).split()
            if norm(A) == norm(B):
                continue  # only dot-leader regrouping
            out.append(f'{tag}: "{A[:80]}" -> "{B[:80]}"')
    return out[:limit]

# ---------- find ----------
def cmd_find(a):
    x = os.path.join(a.work, 'x')
    if os.path.exists(x): shutil.rmtree(x)
    zipfile.ZipFile(a.imscc).extractall(x)
    pdfs = []
    for root, _, files in os.walk(os.path.join(x, 'web_resources')):
        for f in files:
            if f.lower().endswith('.pdf'):
                rel = os.path.relpath(os.path.join(root, f), x)
                txt = sh('pdftotext', '-l', '1', os.path.join(x, rel), '-').stdout.lower()
                score = 3*('syllabus' in f.lower()) + ('syllabus' in txt) + ('office hours' in txt) + ('grading' in txt)
                pdfs.append((score, rel))
    pdfs.sort(key=lambda t: (-t[0], t[1]))
    print('Unpacked to', x)
    for s, rel in pdfs[:10]:
        print(f'  score={s}  {rel}')

# ---------- to-docx ----------
def unwrap_misnested_hyperlinks(docx_in, docx_out):
    z = zipfile.ZipFile(docx_in)
    root = etree.fromstring(z.read('word/document.xml'))
    n = 0
    for hl in root.xpath('//w:r/w:hyperlink', namespaces=NS):
        outer = hl.getparent(); parent = outer.getparent(); idx = parent.index(outer)
        orpr = outer.find('w:rPr', NS)
        for r in hl.findall('w:r', NS):
            rpr = r.find('w:rPr', NS)
            if rpr is not None: r.remove(rpr)
            if orpr is not None: r.insert(0, etree.fromstring(etree.tostring(orpr)))
            parent.insert(idx, r); idx += 1
        parent.remove(outer); n += 1
    tmp = docx_out + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for i in z.infolist():
            data = z.read(i.filename)
            if i.filename == 'word/document.xml':
                data = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
            out.writestr(i, data)
    os.replace(tmp, docx_out)
    return n

def render(docx, pdf_out):
    outdir = os.path.dirname(os.path.abspath(pdf_out)) or '.'
    r = sh('soffice', '--headless', '--convert-to', 'pdf', '--outdir', outdir, docx)
    produced = os.path.join(outdir, os.path.splitext(os.path.basename(docx))[0] + '.pdf')
    if not os.path.exists(produced): sys.exit('render failed: ' + r.stderr)
    if os.path.abspath(produced) != os.path.abspath(pdf_out): shutil.move(produced, pdf_out)

def cmd_to_docx(a):
    from pdf2docx import Converter
    raw = a.out + '.raw.docx'
    c = Converter(a.pdf); c.convert(raw); c.close()
    n = unwrap_misnested_hyperlinks(raw, a.out); os.remove(raw)
    print(f'Wrote {a.out} (repaired {n} misnested hyperlinks)')
    chk = a.out[:-5] + '.roundtrip.pdf'
    render(a.out, chk)
    print(f'Pages: original {pages(a.pdf)}, round trip {pages(chk)}')
    d = word_diff(a.pdf, chk)
    print('Text differences vs original:' if d else 'Text identical to original.')
    for w in weekday_problems(a.pdf): print('  WEEKDAY MISMATCH in original:', w)
    for line in d: print('  ', line)
    sections = etree.fromstring(zipfile.ZipFile(a.out).read('word/document.xml')).xpath('//w:sectPr[w:cols[@w:num>1]]', namespaces=NS)
    if sections: print(f'WARNING: {len(sections)} multi-column section(s); check page images (likely a side-by-side block).')

# ---------- replace ----------
def para_replace(p, old, new):
    """Replace old->new inside one paragraph even when old spans several runs.
    New text takes the formatting of the run where the match starts."""
    runs = [r for r in p.iter(f'{{{W}}}r') if r.find('w:t', NS) is not None]
    ts = [r.find('w:t', NS) for r in runs]
    full = ''.join(t.text or '' for t in ts)
    k = full.find(old)
    if k < 0: return False
    pos = 0; start_i = None
    spans = []
    for i, t in enumerate(ts):
        L = len(t.text or ''); spans.append((pos, pos+L)); pos += L
    end = k + len(old)
    first = True
    for i, (s, e) in enumerate(spans):
        if e <= k or s >= end: continue
        txt = ts[i].text or ''
        a0, b0 = max(k, s) - s, min(end, e) - s
        if first:
            ts[i].text = txt[:a0] + new + txt[b0:]; first = False
        else:
            ts[i].text = txt[:a0] + txt[b0:]
        ts[i].set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
    return True

def cmd_replace(a):
    z = zipfile.ZipFile(a.docx)
    root = etree.fromstring(z.read('word/document.xml'))
    done = 0
    for p in root.iter(f'{{{W}}}p'):
        while (a.count is None or done < a.count) and para_replace(p, a.old, a.new):
            done += 1
            if a.new.find(a.old) >= 0: break  # avoid infinite loop when new contains old
    if done == 0: sys.exit(f'NOT FOUND: "{a.old}" (check the exact text with `render` output or pdftotext)')
    tmp = a.docx + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for i in z.infolist():
            out.writestr(i, etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
                         if i.filename == 'word/document.xml' else z.read(i.filename))
    os.replace(tmp, a.docx)
    print(f'Replaced {done} occurrence(s): "{a.old}" -> "{a.new}"')

# ---------- weekday check ----------
def weekday_problems(pdf):
    import datetime
    txt = ' '.join(pdf_words(pdf))
    months = 'January February March April May June July August September October November December'.split()
    days = 'Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split()
    out = []
    for m in re.finditer(r'(%s),?\s+(%s)\.?\s+(\d{1,2}),?\s+(\d{4})' % ('|'.join(days), '|'.join(months)), txt):
        d = datetime.date(int(m.group(4)), months.index(m.group(2)) + 1, int(m.group(3)))
        if days[d.weekday()] != m.group(1):
            out.append(f'"{m.group(0)}" but that date is a {days[d.weekday()]}')
    return out

# ---------- render ----------
def cmd_render(a):
    render(a.docx, a.out)
    for w in weekday_problems(a.out): print('  WEEKDAY MISMATCH', w)
    print(f'Wrote {a.out}, pages: {pages(a.out)}' + (f' (original {pages(a.ref)})' if a.ref else ''))
    if a.ref:
        for line in word_diff(a.ref, a.out, 200): print('  ', line)

# ---------- repack ----------
def cmd_repack(a):
    """Swap each edited PDF in, rezip, and allow NO other added/removed files (no .docx etc.)."""
    x = os.path.join(a.work, 'x')
    swaps = []
    for sw in a.swap:
        if len(sw) not in (2, 3): sys.exit('--swap OLD_HREF NEW_PDF [NEW_NAME]')
        old_href, new_pdf = sw[0], sw[1]
        if not new_pdf.lower().endswith('.pdf'): sys.exit('only PDFs go into the package: ' + new_pdf)
        new_href = old_href if len(sw) == 2 else os.path.join(os.path.dirname(old_href), sw[2])
        swaps.append((old_href, new_pdf, new_href))
    for old_href, new_pdf, new_href in swaps:
        old_abs = os.path.join(x, old_href)
        if not os.path.exists(old_abs): sys.exit('old href not in package: ' + old_href)
        shutil.copyfile(new_pdf, old_abs)
        if new_href == old_href: continue
        os.rename(old_abs, os.path.join(x, new_href))
        q = lambda s: urllib.parse.quote(s)
        old_name, new_name = os.path.basename(old_href), os.path.basename(new_href)
        old_rel = old_href.split('web_resources/', 1)[1]; new_rel = new_href.split('web_resources/', 1)[1]
        pairs = [(old_href, new_href), (f'<title>{old_name}</title>', f'<title>{new_name}</title>'),
                 ('$IMS-CC-FILEBASE$/' + q(old_rel), '$IMS-CC-FILEBASE$/' + q(new_rel)),
                 ('%24IMS-CC-FILEBASE%24/' + q(old_rel), '%24IMS-CC-FILEBASE%24/' + q(new_rel))]
        for root, _, files in os.walk(x):
            for f in files:
                if not f.endswith(('.xml', '.html', '.qti')): continue
                p = os.path.join(root, f); s = open(p, encoding='utf-8').read(); s2 = s
                for o, n in pairs: s2 = s2.replace(o, n)
                if s2 != s:
                    open(p, 'w', encoding='utf-8').write(s2); print('  updated', os.path.relpath(p, x))
    # zip: imsmanifest.xml first, like Canvas
    with zipfile.ZipFile(a.out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(x, 'imsmanifest.xml'), 'imsmanifest.xml')
        for root, _, files in os.walk(x):
            for f in files:
                p = os.path.join(root, f); rel = os.path.relpath(p, x)
                if rel != 'imsmanifest.xml': z.write(p, rel)
    # validate
    z = zipfile.ZipFile(a.out); names = set(z.namelist()); errs = []
    if z.testzip(): errs.append('corrupt zip member')
    for n in names:
        if n.endswith('.xml'):
            try: etree.fromstring(z.read(n))
            except Exception as e: errs.append(f'bad XML {n}: {e}')
    man = etree.fromstring(z.read('imsmanifest.xml'))
    for f in man.xpath('//*[local-name()="file"]/@href'):
        if f not in names: errs.append('manifest points to missing file: ' + f)
    for old_href, _, new_href in swaps:
        if new_href not in names: errs.append('new PDF missing: ' + new_href)
        if old_href != new_href and old_href in names: errs.append('old PDF still present: ' + old_href)
    orig = {n for n in zipfile.ZipFile(a.orig).namelist() if not n.endswith('/')}
    names_f = {n for n in names if not n.endswith('/')}
    ok_add = {n for o, _, n in swaps if o != n}; ok_del = {o for o, _, n in swaps if o != n}
    for n in sorted(names_f - orig - ok_add): errs.append('unexpected file added (only swapped PDFs allowed): ' + n)
    for n in sorted(orig - names_f - ok_del): errs.append('file lost from original package: ' + n)
    print(f'Wrote {a.out}; {len(swaps)} PDF(s) swapped; errors: {len(errs)}')
    for e in errs: print('  ERROR', e)
    sys.exit(1 if errs else 0)

# ---------- home page PDFs ----------
FILEBASE = re.compile(r'(?:\$IMS-CC-FILEBASE\$|%24IMS-CC-FILEBASE%24)/([^"\'?#<> ]+)')

def _pdf_links(html_path, x):
    s = open(html_path, encoding='utf-8', errors='ignore').read()
    out = []
    for m in FILEBASE.finditer(s):
        rel = 'web_resources/' + urllib.parse.unquote(m.group(1))
        if rel.lower().endswith('.pdf') and rel not in out:
            out.append(rel)
    return out

def cmd_home(a):
    """Report what the course home page is and which PDFs it links to."""
    x = os.path.join(a.work, 'x')
    cs = os.path.join(x, 'course_settings', 'course_settings.xml')
    view = ''
    if os.path.exists(cs):
        v = [e.text for e in etree.parse(cs).getroot().iter() if _ln(e.tag) == 'default_view']
        view = (v[0] or '').strip() if v else ''
    print(f'Home page (default_view): {view or "unknown"}')
    pages = []
    if a.page:
        pages = [a.page]
    elif view == 'syllabus':
        pages = ['course_settings/syllabus.html']
    elif view in ('wiki', ''):
        wc = os.path.join(x, 'wiki_content')
        for f in sorted(os.listdir(wc)) if os.path.isdir(wc) else []:
            t = open(os.path.join(wc, f), encoding='utf-8', errors='ignore').read()
            front = re.search(r'name="front_page"\s+content="true"', t)
            title = re.search(r'<title>(.*?)</title>', t, re.S)
            title = title.group(1).strip() if title else f
            if front or re.search(r'home|welcome|start here|front', title, re.I):
                print(f'  candidate front page: wiki_content/{f}  title="{title}"' + ('  [front_page]' if front else ''))
                if front: pages = ['wiki_content/' + f]
        if not pages: print('  No page marked front_page; ask the user which page is Home and rerun with --page.')
    pdfs = []
    for p in pages:
        for rel in _pdf_links(os.path.join(x, p), x):
            if rel not in pdfs: pdfs.append(rel)
    if view == 'modules' and not a.page:
        man = etree.parse(os.path.join(x, 'imsmanifest.xml')).getroot()
        href = {r.get('identifier'): (r.get('href') or next((f.get('href') for f in r if _ln(f.tag) == 'file'), ''))
                for r in man.iter() if _ln(r.tag) == 'resource'}
        mm = os.path.join(x, 'course_settings', 'module_meta.xml')
        for it in etree.parse(mm).getroot().iter() if os.path.exists(mm) else []:
            if _ln(it.tag) != 'item': continue
            kids = {_ln(c.tag): (c.text or '').strip() for c in it}
            h = href.get(kids.get('identifierref', ''), '')
            if kids.get('content_type') == 'Attachment' and h.lower().endswith('.pdf') and h not in pdfs:
                pdfs.append(h)
    if pages: print('Page(s) scanned:', ', '.join(pages))
    print(f'{len(pdfs)} PDF(s) linked from the home page:')
    for rel in pdfs:
        p = os.path.join(x, rel)
        if not os.path.exists(p):
            print(f'  MISSING in package: {rel}'); continue
        info = sh('pdfinfo', p).stdout
        creator = ' / '.join(m.group(1).strip() for m in re.finditer(r'(?:Creator|Producer):\s+(.*)', info))
        words = len(pdf_words(p))
        scan = '  SCANNED? (almost no text; cannot be edited via Word)' if words < 30 * max(pages_(p), 1) else ''
        print(f'  {rel}\n      pages={pages_(p)} words={words} made_by="{creator}"{scan}')

def pages_(p):
    return max(pages(p), 0)

# ---------- canvas dates (assignments, quizzes/exams, discussions, events, modules) ----------
DATE_FIELDS = {'due_at', 'unlock_at', 'lock_at', 'all_day_date', 'peer_reviews_due_at',
               'show_correct_answers_at', 'hide_correct_answers_at', 'delayed_post_at',
               'todo_date', 'publish_at', 'start_at', 'end_at', 'conclude_at'}
ISO = re.compile(r'^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$')
EXAM = re.compile(r'\b(exam|midterm|final|test|quiz)\b', re.I)
TEXT_DATE = re.compile(r'\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(st|nd|rd|th)?\b'
                       r'|\b\d{1,2}/\d{1,2}(/\d{2,4})?\b')

def _ln(tag):
    return etree.QName(tag).localname if isinstance(tag, str) else ''

def _kind(rel, root):
    f = os.path.basename(rel)
    return {'assignment_settings.xml': 'assignment', 'assessment_meta.xml': 'quiz/exam',
            'events.xml': 'calendar event', 'module_meta.xml': 'module',
            'course_settings.xml': 'course'}.get(f, 'discussion' if 'topic' in _ln(root.tag).lower() else _ln(root.tag))

def _title(el):
    while el is not None:
        for c in el:
            if _ln(c.tag) == 'title' and (c.text or '').strip():
                return c.text.strip()
        el = el.getparent()
    return ''

def _parse(raw, tz, naive_local):
    import datetime as dt
    if len(raw) == 10:
        return dt.date.fromisoformat(raw)
    d = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
    if d.tzinfo is None:
        d = d.replace(tzinfo=tz if naive_local else dt.timezone.utc)
    return d.astimezone(tz)

def _fmt_local(v):
    return v.strftime('%Y-%m-%d %H:%M %a') if hasattr(v, 'hour') else v.strftime('%Y-%m-%d %a')

def _to_raw(orig, local, tz, naive_local):
    """Write the approved local value back in the same shape as the original string."""
    import datetime as dt
    if len(orig) == 10:
        return local.strftime('%Y-%m-%d')
    secs = orig[16:17] == ':'
    fmt = '%Y-%m-%dT%H:%M:%S' if secs else '%Y-%m-%dT%H:%M'
    aware = local.replace(tzinfo=tz)
    if orig.endswith('Z'):
        return aware.astimezone(dt.timezone.utc).strftime(fmt) + 'Z'
    if re.search(r'[+-]\d{2}:?\d{2}$', orig):
        return aware.isoformat(timespec='seconds' if secs else 'minutes')
    return (aware if naive_local else aware.astimezone(dt.timezone.utc)).strftime(fmt)

def _ranges(specs):
    import datetime as dt
    out = []
    for s in specs or []:
        a, _, b = s.partition('..')
        out.append((dt.date.fromisoformat(a), dt.date.fromisoformat(b or a)))
    return out

def _scan(x):
    for root_dir, _, files in os.walk(x):
        if os.path.relpath(root_dir, x).split(os.sep)[0] == 'web_resources':
            continue
        for f in sorted(files):
            if f.endswith(('.xml', '.qti')):
                p = os.path.join(root_dir, f)
                try: tree = etree.parse(p)
                except Exception: continue
                yield os.path.relpath(p, x), tree

def cmd_dates(a):
    """List every date field in the unpacked course, with a week-aligned proposal."""
    import csv, datetime as dt
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(a.tz); x = os.path.join(a.work, 'x')
    os_, ns_ = dt.date.fromisoformat(a.old_start), dt.date.fromisoformat(a.new_start)
    ne = dt.date.fromisoformat(a.new_end) if a.new_end else None
    om, nm = os_ - dt.timedelta(os_.weekday()), ns_ - dt.timedelta(ns_.weekday())
    closed, old_closed = _ranges(a.closed), _ranges(a.old_closed)
    rows = []
    for rel, tree in _scan(x):
        root = tree.getroot()
        if rel.endswith('course_settings.xml'):
            tzel = [e.text for e in root.iter() if _ln(e.tag) == 'time_zone']
            if tzel: print(f'Course time_zone in export: {tzel[0]}  (using --tz {a.tz})')
        for idx, el in enumerate(root.iter()):
            cands = [('', el.text)] if _ln(el.tag) in DATE_FIELDS else []
            cands += [(k, v) for k, v in el.attrib.items() if _ln(k) in DATE_FIELDS]
            for attr, raw in cands:
                raw = (raw or '').strip()
                if not ISO.match(raw): continue
                cur = _parse(raw, tz, a.naive_local)
                d = cur.date() if hasattr(cur, 'hour') else cur
                nd = nm + (d - om)   # same week of term, same weekday
                prop = cur.replace(year=nd.year, month=nd.month, day=nd.day) if hasattr(cur, 'hour') else nd
                title = _title(el); flags = []
                if nd.weekday() >= 5: flags.append('weekend')
                if any(s <= nd <= e for s, e in closed): flags.append('closed/break')
                if nd < ns_ or (ne and nd > ne): flags.append('outside new term')
                if any(s <= d <= e for s, e in old_closed): flags.append('old date was in a break')
                if EXAM.search(title): flags.append('EXAM: check official exam slot')
                rows.append({'row': len(rows) + 1, 'kind': _kind(rel, root), 'title': title,
                             'field': _ln(attr) if attr else _ln(el.tag),
                             'current_local': _fmt_local(cur), 'proposed_local': _fmt_local(prop),
                             'flags': '; '.join(flags), 'approved': '',
                             'file': rel, 'node': idx, 'attr': attr, 'current_raw': raw})
    rows.sort(key=lambda r: (r['current_local'], r['title']))
    for i, r in enumerate(rows, 1): r['row'] = i
    with open(a.out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ['row'])
        w.writeheader(); w.writerows(rows)
    print(f'{len(rows)} date field(s) -> {a.out}')
    for r in rows:
        print(f"  {r['row']:>3} {r['kind']:<14} {r['title'][:38]:<38} {r['field']:<14} "
              f"{r['current_local']:<22} -> {r['proposed_local']:<22} {r['flags']}")
    # dates written as text inside descriptions/pages: report only, edited by hand after approval
    hits = 0
    for root_dir, _, files in os.walk(x):
        if os.path.relpath(root_dir, x).split(os.sep)[0] == 'web_resources': continue
        for f in files:
            if not f.endswith(('.html', '.xml')): continue
            p = os.path.join(root_dir, f)
            txt = re.sub(r'<[^>]+>', ' ', open(p, encoding='utf-8', errors='ignore').read())
            for m in TEXT_DATE.finditer(txt):
                if hits == 0: print('Dates written as text in pages/descriptions (not in the CSV):')
                hits += 1
                ctx = ' '.join(txt[max(0, m.start() - 40): m.end() + 40].split())
                print(f'  {os.path.relpath(p, x)}: "{m.group(0)}" in ...{ctx}...')

def cmd_apply_dates(a):
    """Write only rows whose 'approved' column holds a value (not blank, not 'keep')."""
    import csv, datetime as dt
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(a.tz); x = os.path.join(a.work, 'x')
    rows = [r for r in csv.DictReader(open(a.plan, encoding='utf-8'))
            if r['approved'].strip() and r['approved'].strip().lower() != 'keep']
    trees, n = {}, 0
    for r in rows:
        tree = trees.setdefault(r['file'], etree.parse(os.path.join(x, r['file'])))
        el = list(tree.getroot().iter())[int(r['node'])]
        cur = (el.get(r['attr']) if r['attr'] else el.text or '').strip()
        if cur != r['current_raw']:
            sys.exit(f"row {r['row']}: file changed ({cur!r} != {r['current_raw']!r}); rerun `dates`")
        m = re.match(r'^(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2}))?', r['approved'].strip())
        if not m: sys.exit(f"row {r['row']}: approved value {r['approved']!r} is not YYYY-MM-DD [HH:MM]")
        if len(cur) == 10 or not m.group(2):
            if len(cur) != 10: sys.exit(f"row {r['row']}: needs a time (YYYY-MM-DD HH:MM)")
            local = dt.date.fromisoformat(m.group(1))
        else:
            local = dt.datetime.strptime(f'{m.group(1)} {m.group(2)}', '%Y-%m-%d %H:%M')
            old_local = _parse(cur, tz, a.naive_local)
            if (local.hour, local.minute) == (old_local.hour, old_local.minute):
                local = local.replace(second=old_local.second)  # keep 23:59:59 deadlines exact
        new = _to_raw(cur, local, tz, a.naive_local)
        if r['attr']: el.set(r['attr'], new)
        else: el.text = new
        n += 1
        print(f"  {r['row']:>3} {r['title'][:40]:<40} {r['field']:<12} {cur} -> {new}")
    for rel, tree in trees.items():
        tree.write(os.path.join(x, rel), xml_declaration=True, encoding='UTF-8')
    # consistency: all_day_date must match the local date of due_at in the same file
    for rel, tree in trees.items():
        vals = {_ln(e.tag): (e.text or '').strip() for e in tree.getroot() if _ln(e.tag) in ('due_at', 'all_day_date')}
        if vals.get('due_at') and vals.get('all_day_date') and ISO.match(vals['due_at']):
            if str(_parse(vals['due_at'], tz, a.naive_local).date()) != vals['all_day_date']:
                print(f'  WARNING {rel}: all_day_date {vals["all_day_date"]} != due_at local date')
    print(f'Applied {n} approved date(s).')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('find'); p.add_argument('--imscc', required=True); p.add_argument('--work', required=True)
    p = sp.add_parser('to-docx'); p.add_argument('--pdf', required=True); p.add_argument('--out', required=True)
    p = sp.add_parser('replace'); p.add_argument('--docx', required=True); p.add_argument('--old', required=True); p.add_argument('--new', required=True); p.add_argument('--count', type=int)
    p = sp.add_parser('render'); p.add_argument('--docx', required=True); p.add_argument('--out', required=True); p.add_argument('--ref')
    p = sp.add_parser('repack'); p.add_argument('--work', required=True); p.add_argument('--orig', required=True); p.add_argument('--swap', nargs='+', action='append', required=True); p.add_argument('--out', required=True)
    p = sp.add_parser('home'); p.add_argument('--work', required=True); p.add_argument('--page')
    p = sp.add_parser('dates'); p.add_argument('--work', required=True); p.add_argument('--old-start', required=True); p.add_argument('--new-start', required=True); p.add_argument('--new-end'); p.add_argument('--closed', nargs='*'); p.add_argument('--old-closed', nargs='*'); p.add_argument('--tz', required=True, help='course time zone, IANA name, e.g. America/New_York'); p.add_argument('--naive-local', action='store_true'); p.add_argument('--out', required=True)
    p = sp.add_parser('apply-dates'); p.add_argument('--work', required=True); p.add_argument('--plan', required=True); p.add_argument('--tz', required=True, help='course time zone, IANA name, e.g. America/New_York'); p.add_argument('--naive-local', action='store_true')
    a = ap.parse_args()
    {'find': cmd_find, 'to-docx': cmd_to_docx, 'replace': cmd_replace, 'render': cmd_render, 'repack': cmd_repack,
     'dates': cmd_dates, 'apply-dates': cmd_apply_dates, 'home': cmd_home}[a.cmd](a)
