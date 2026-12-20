---
name: "canvas-syllabus-update"
description: "Update any university's Canvas course export (.imscc) for a new term: every PDF linked from the course Home page (syllabus, schedules, handouts) gets new dates via an editable Word file, plus every assignment, quiz and exam date in Canvas, all from the university's official academic calendar, which the skill finds online after asking for the university's name; the repacked .imscc includes approved PDF and Canvas date changes, with editable Word files delivered separately."
---

# Canvas syllabus and Home page PDF update

Update EVERY PDF linked from the course Home page (syllabus, course
schedule, project handouts, ...) AND all Canvas assignment due dates, quiz and
exam dates in a Canvas course export. Each PDF gets its own Word file for
editing. Result:
- a new `.imscc` containing approved PDF replacements, Canvas date edits, and
  necessary link/metadata updates (Word files and work files never go inside the package),
- each updated PDF and its Word file, delivered separately.

Every PDF and Canvas must end up agreeing on every date.

## The one rule: never decide for the user

Every change is proposed, explained, and explicitly approved before it is
written. That includes things that look obvious (the term name, a typo, a
date that the calendar makes certain). Suggesting is your job; deciding is
theirs. A wrong date in a syllabus gets planned around by 80 students.

Concretely:
- Never call `replace` on any Word file for a change the user has not approved in this conversation.
- Never fill an `approved` cell in `dates.csv` (or run `apply-dates`) for a date the user has not approved.
- If an answer is ambiguous ("looks fine", "mostly yes"), ask which items it covers.
- If you notice something new mid-way (a second date, a typo), stop and ask; do not fold it in.
- Use AskUserQuestion when available for choices; otherwise ask in plain text and wait.
- "Just do it" or "use your judgement" still needs one yes on each full table (steps 5 and 6).

There are seven approval gates below (marked **GATE**). Do not skip or merge
them unless the user explicitly asks to merge; even then, get a yes on the
full change table before editing.

## Setup (once per session)

```bash
pip install pdf2docx python-docx lxml --break-system-packages -q
which soffice pdftotext pdfinfo pdftoppm   # LibreOffice + poppler must exist
```

Write the two helper files from the **Helper scripts** section at the end of
this file into a work folder `W` (e.g. `W=$PWD/syllabus_work`), then copy the
user's `.imscc` there. Never modify the user's upload in place.

## Workflow

### 1. Find the Home page PDFs  (GATE 1)

```bash
python3 $W/syllabus_tool.py find --imscc $W/course.imscc --work $W   # unpack to $W/x/
python3 $W/syllabus_tool.py home --work $W
```

`home` reads the course's Home setting (`default_view` in course_settings.xml)
and lists every PDF the Home page links to:
- `wiki` (a front page): scans the page marked `front_page`; if none is
  marked, it lists likely candidates. Ask the user which page is Home and rerun
  with `--page wiki_content/<file>.html`.
- `syllabus`: scans the Canvas Syllabus page.
- `modules`: lists every PDF placed in the modules.
- Other views (`assignments`, `feed`): no PDFs on Home; tell the user and ask
  which page or module they mean.

For each PDF it prints pages, word count and the program that made it. A PDF
flagged `SCANNED?` has no real text and cannot be edited through Word: tell
the user and ask for the source file, or leave that PDF unchanged.

Show the list (file name, where it is linked) and ask: "These N PDFs are
linked from Home. Update all of them?" Also mention PDFs NOT on Home that
carry the old term label (e.g. `Fa24` in the name) and ask whether to add
them. The approved list is the working set for steps 2 to 9; give each PDF a
short tag (S = syllabus, P = project handout, ...) for table numbering.

### 2. Choose the editable source for each PDF  (GATE 2)

Check `pdfinfo` Creator/Producer of every PDF in the working set. If it says
Word (e.g. "PDFMaker for Word", "Microsoft Word"), the instructor has the
original .docx somewhere. Ask once, listing all PDFs:

> Converting a PDF back to Word is lossy. If you have the original .docx for
> any of these, the result will be cleaner. For each one: (a) send the
> original .docx, or (b) let me convert the PDF?

If they send a .docx, skip the conversion for that PDF and use it directly
(still run `render --ref` against the old PDF to see what differs). A PDF made
from PowerPoint or LaTeX converts poorly; ask for the .pptx/.tex, or offer to
leave it unchanged.

### 3. Convert each PDF and check fidelity

One Word file per PDF, in `$W/docs/`, named after the PDF:

```bash
mkdir -p $W/docs
python3 $W/syllabus_tool.py to-docx --pdf "$W/x/<pdf href>" --out "$W/docs/<pdf stem>.docx"
```

It runs pdf2docx, repairs hyperlinks that pdf2docx nests inside runs (these
make LibreOffice silently drop text), renders a round-trip PDF, and reports:
page count old vs round trip, word-level text differences, weekday/date
mismatches already in the original, and multi-column sections.

Then look at it: `pdftoppm -r 50 -png` both PDFs and view the page images
side by side with the Read tool. Common breakages and fixes:

| Symptom | Fix |
|---|---|
| Side-by-side block (grading weights for two sections, two-column lists) collapses or spills to an extra page; tool warns about multi-column sections | Rebuild that block with `cols2table.rebuild()` (below), taking column contents from `pdftotext -layout` of the original |
| Missing space where a line wrapped ("reason.The") | Tool shows it as a text difference; it is a conversion artefact, fix it with `replace` after telling the user (it restores the original text, so list it as a "conversion repair" in the table) |
| Font substituted (Calibri to Carlito) | Metric compatible, usually fine; mention it only if layout shifts |
| Tables or headers badly broken beyond repair | Stop and ask the user for the original .docx |

Do not continue until every round trip has the same page count and no text
differences except ones you will list as conversion repairs. Keep all work
files (`.docx`, `.roundtrip.pdf`) in `$W/docs/`, never inside `$W/x/`.

`cols2table` usage (indices are paragraph indices from python-docx; include
the empty section-break paragraphs just before and after the block):

```python
import sys; sys.path.insert(0, W)
from docx import Document
from cols2table import rebuild
d = Document(f'{W}/docs/<pdf stem>.docx')
i = next(k for k, p in enumerate(d.paragraphs) if p.text.startswith('4383 students'))
rebuild(d, i - 1, i + 3, [[...col 1 lines...], [...col 2 lines...]])
d.save(f'{W}/docs/<pdf stem>.docx')
```

### 4. Old and new term from the university's official calendar  (GATE 3)

Ask these together, skipping anything the user already stated:
- What is the name of your university? If it has several campuses, which one?
- Which term is the course for (e.g. Spring 2027)?

Do not guess the university from the export, a file name or an email address.
If the name fits more than one institution, ask which one is meant.

Then find the calendar yourself with web search; do not ask the user for a
link first:
1. Search for `<university> academic calendar <term year>` and
   `<university> final exam schedule <term year>`.
2. Use only pages or PDFs published by the university itself (registrar,
   academic affairs, or the campus or school site). Check that the domain
   belongs to the university; many outside the US do not use `.edu`.
   Aggregator sites (coursesync, acadcalendar, etc.) are not acceptable
   sources, even when they rank first.
3. Open the page and read the dates there, not from the search snippet. Follow
   the site's own links rather than guessing URLs.
4. Check that the page is for the right academic year, campus, program (law,
   medicine and online programs often have their own calendar) and term type
   (semester, quarter, or a part-of-term session). If more than one calendar
   could apply, ask which one.

Collect for the NEW term: first and last day of classes, holidays, breaks,
final exam week, and the final exam slot for this class's meeting pattern
(the syllabus header usually states it, e.g. "MWF 9:00a - 9:50a"). If the
final exam schedule for that term is not published yet, say so; do not infer a
slot from another term. Some universities publish no central exam schedule; then
ask the user for the slot.

Collect for the OLD term too (the one the export came from): first day of
classes and its breaks. Step 5 needs them to map old due dates onto the new
calendar.

If web search is unavailable, the site cannot be read, or the calendar is not
published yet, say which facts are missing and ask the user for the official
link, the calendar PDF, or the dates. Never fill a gap with a guess or with
another year's dates.

Show what you found with the URL(s) and ask the user to confirm or correct,
including the university and campus, and meeting days/time/room (these can
change between terms).

### 5. Canvas assignment, quiz and exam dates  (GATE 4)

Every dated Canvas item must move to the new term: assignment due/available/until
dates, quiz and exam dates (classic and New Quizzes), graded discussion dates,
calendar events, module unlock dates.

First get the course time zone, which both date commands require as `--tz`:

```bash
grep -rhoE '<time_zone(_edited)?>[^<]+' $W/x --include='*.xml' | sort | uniq -c
```

Pass it as an IANA name (Canvas's "Eastern Time (US & Canada)" is
`America/New_York`). If the export has none or several, or it does not fit the
university's location, ask the user. Then scan all the dates:

```bash
python3 $W/syllabus_tool.py dates --work $W --tz <course time zone> \
  --old-start <old first day> --new-start <new first day> --new-end <new last day> \
  --closed <new holiday/break dates, D or D..D> --old-closed <old break dates> \
  --out $W/dates.csv
```

What it does:
- Reads every `due_at`, `unlock_at`, `lock_at`, `all_day_date`, `peer_reviews_due_at`,
  `show/hide_correct_answers_at`, `delayed_post_at`, `todo_date`, `publish_at`,
  `start_at`, `end_at` in the export's XML (assignment_settings.xml,
  assessment_meta.xml, discussion topics, course_settings/events.xml, module_meta.xml).
- Converts Canvas's UTC timestamps to course local time (`--tz`,
  required) and shows the weekday. It prints the course `time_zone` from
  the export; if it differs from `--tz`, rerun with the right one.
- Proposes a week-aligned date: same week of term, same weekday, same local
  time. DST is handled (an 11:59 pm deadline stays 11:59 pm).
- Flags: `weekend`, `closed/break`, `outside new term`, `old date was in a
  break` (week alignment will usually be wrong around breaks), and `EXAM` for
  titles with exam/midterm/final/test/quiz.
- Lists dates written as text inside assignment descriptions and pages
  ("due Oct 23", "12/10"). These are not in the CSV; they need a text edit.

Sanity check before presenting: pick one or two items the user knows (e.g.
"Homework 1 was due Friday at 11:59 pm") and confirm the `current_local`
column matches. If every time is off by the UTC offset, the export stores local
times: rerun with `--naive-local`.

Present ONE table grouped by item (not by field), in date order:

| # | Item | Field | Current (local) | Proposed | Flags / why |
|---|---|---|---|---|---|
| 1 | Homework 1 | due | Fri 2024-09-06 23:59 | Fri 2027-01-29 23:59 | week 2, same weekday |
| 4 | Midterm Exam | due | Wed 2024-10-16 15:00 | A: Wed 2027-03-10 15:00 (week 8) / B: ? | EXAM; A falls the week before spring break |
| 9 | Final Exam | available | Tue 2024-12-10 08:00 | <official final exam slot> | EXAM; university final exam schedule URL |

Rules for this table:
- Final exams take the date and time from the university's final exam schedule for the
  class's meeting pattern, never from the week shift. If it is not published,
  mark `?` and say so.
- Midterms and in-class exams: propose the week-aligned date, and when a break
  or holiday shifts things, give options A/B with the reason for each.
- Any flagged row needs its own explicit answer; "approve all" does not cover a
  row with a `?`.
- Linked fields move together: due/available/until of one item, and a quiz's
  `due_at` in both the quiz and its nested assignment element (the CSV shows
  both rows). Keep `lock_at` after `due_at` and `unlock_at` before it.
- "keep" is a valid answer (e.g. an item that has no date next term).
- Text dates found in descriptions: list them as extra rows with the quoted
  context; if approved, edit that HTML in `$W/x/` with an exact string replace.

Ask: "Approve all, or tell me which numbers to change/keep?" Iterate until
every row has an approved value or "keep". Then write the answers into the
`approved` column of `$W/dates.csv` (format `YYYY-MM-DD HH:MM` local, or
`YYYY-MM-DD` for date-only fields, or `keep`) and apply:

```bash
python3 "$W"/syllabus_tool.py apply-dates --work "$W" --plan "$W/dates.csv" --tz <same timezone used for dates>
```

Use the same `--tz` and, when applicable, `--naive-local` settings for scanning
and applying. It writes only filled rows, stops without writing anything if an
indexed date value changed since the scan (rerun `dates`), retains UTC notation
for UTC inputs and preserves deadline seconds (such as 23:59:59) when the local
hour/minute is unchanged, and
warns if an assignment's `all_day_date` no longer matches its due date. Rerun
`dates` afterwards and show the user the new local dates as a final check.

Keep the approved Canvas dates at hand: the PDF tables in step 6 must use
the same dates for the same items.

### 6. Build a change table for each PDF  (GATE 5, the main one)

Do this for every PDF in the working set, one table per PDF, presented one PDF
at a time (number rows with the PDF's tag: S1, S2, ... P1, P2, ...). Extract
the text (`pdftotext -layout`) and list every item that could need an update.
Look for:
- Term labels: "Fall 2024", "Fa24", "2024-2025"
- Dates of any form: "December 10", "12/10", "Dec. 10", "10.23", week tables, "Week 5".
  For every assignment, quiz or exam the PDF dates, propose the value
  approved for that item in step 5 (cite "Canvas row #n"). If the PDF and
  Canvas disagreed in the old term, show both and ask which is right.
  The same item dated in two PDFs (e.g. the syllabus schedule and the project
  handout) must get the same new date; point out any conflict.
- Final exam sentence (date, weekday, time)
- Meeting days/time/room; office hours; instructor/TA names and contact; Zoom links
- Pre-existing errors: weekday/date mismatches (the tool reports them), wrong year
- Policy boilerplate that the university updates yearly (Title IX, accommodations, mental health,
  emergency). Only flag; do not rewrite boilerplate unless the user supplies or approves text.
- Conversion repairs from step 3

Present each PDF's table under its file name, rows in document order:

**Syllabus Fa24.pdf**

| # | Where (quote ~8 words of context) | Current | Proposed | Why / source |
|---|---|---|---|---|
| S1 | Header | Fall 2024 | Spring 2027 | new term (user) |
| S2 | "The final exam is scheduled for ..." | Tuesday, December 10, 2023, 8:00a-10:00a | <from final exam schedule> | university schedule URL; note: original weekday was wrong |
| S3 | Office hours | M 2:00p - 3:00p, R 10:00a - 11:00a | ? | needs your input |

Rules for the table:
- Put `?` in Proposed when you have no sourced suggestion; ask for the value.
- When a date has more than one sensible mapping (same week number vs same
  class meeting vs avoiding a holiday), give options A/B with the reason for each.
- Flag any proposed date that falls on a university holiday, break, weekend, or outside the term.
- Keep items the user wants unchanged in the table marked "keep"; that is a decision too.

Ask per PDF: "Approve all, or tell me which numbers to change/keep?" Record
exactly what they said. Iterate until every row of every table has an
approved value or "keep". Do not start editing until all tables are approved,
so a date changed in one table can be checked against the others.

### 7. Apply the approved edits to each Word file

For each approved row, one call on that PDF's Word file (exact current text,
including punctuation):

```bash
python3 $W/syllabus_tool.py replace --docx "$W/docs/<pdf stem>.docx" --old "Fall 2024" --new "Spring 2027"
```

`replace` works across formatting runs and keeps the formatting of the
first matched character. `NOT FOUND` means the text differs slightly
(line-wrap spaces, en dash vs hyphen, non-breaking space); inspect the
paragraph with python-docx and retry with the exact text. Use `--count 1`
when the same text appears in places with different approved values.

For new content (a new paragraph, a new policy), use python-docx and copy the
formatting from a neighbouring paragraph, only with user-approved wording.

### 8. Render and preview every PDF  (GATE 6)

```bash
python3 $W/syllabus_tool.py render --docx "$W/docs/<pdf stem>.docx" --out "$W/docs/<new name>.pdf" --ref "$W/x/<old pdf href>"
```

For each PDF, the word diff against its old version must show exactly that
PDF's approved rows and nothing else. Any WEEKDAY MISMATCH is a blocker:
report it and ask. Render page images, look at every page, then send the user
all new PDFs together (SendUserFile) with, per PDF, the changes as applied
(old -> new). Ask for approval of each PDF. If they want more changes, go back
to step 6 for just those items (step 5 for Canvas dates).

### 9. File names and repack  (GATE 7)

Ask, in one table, whether to rename each PDF (e.g. `... Fa24 syllabus.pdf` ->
`... Sp27 syllabus.pdf`). Recommend renaming when the old name carries a term
label, and say that renaming also updates the Home page links and module item
titles.

One repack call with a `--swap` per PDF (the third value is the new name;
omit it to keep the old name):

```bash
python3 $W/syllabus_tool.py repack --work $W --orig $W/course.imscc \
  --swap "web_resources/.../Syllabus Fa24.pdf" "$W/docs/Syllabus Sp27.pdf" "Syllabus Sp27.pdf" \
  --swap "web_resources/.../Project Fa24.pdf"  "$W/docs/Project Sp27.pdf" \
  --out "$W/<course>-updated.imscc"
```

Repack swaps each PDF, updates `imsmanifest.xml`, `module_meta.xml`, and the
`$IMS-CC-FILEBASE$` links on the Home page and elsewhere, rezips with the
manifest first, and validates: XML parses, every manifest file exists, each
new PDF present and each renamed old one gone, and, compared with the
original package, NO other file added or lost. A stray `.docx` or render file
in `$W/x/` fails the check. It must print `errors: 0`; otherwise fix and rerun.
The Canvas date edits from step 5 live in `$W/x/` and are packed in the same
pass.

### 10. Deliver

Send with SendUserFile:
- the updated `.imscc` (approved PDFs, Canvas dates, and required links/metadata changed),
- every new PDF,
- every edited Word file, as separate downloads, so next term starts from
  Word, not from a PDF. They are NOT inside the `.imscc`.

If the session is linked to the user's computer and they want the files in a
folder, commit them there too.

Tell the user how to get it into Canvas:
- **Full package (required when step 5 changed any date):** Settings > Import
  Course Content > "Canvas Course Export Package", choose the .imscc. Import
  into the new (empty) course shell. Leave "Adjust events and due dates"
  UNCHECKED: the dates are already moved, and checking it shifts them a second
  time. Importing into a course that already has this content overwrites
  matching items.
- **Only the PDFs changed (every Canvas date row was "keep"):** in the
  course, Files, upload each new PDF. If they kept the file name, Canvas asks
  to replace the old file, which keeps the Home page and module links working.
  If renamed, the Home page links must be edited by hand, so the full package
  is simpler. Say plainly that uploading only PDFs does NOT carry any Canvas
  date changes.

After import, suggest a spot check in Canvas: open the course Calendar and
the Syllabus page's auto-generated course summary, and compare two or three
items against the approved table.

Also remind them, once and briefly, of what this skill did not touch: PDFs
and other files not linked from Home (unless they added them in step 1), and
any PDF left unchanged (scanned, or no source). The `canvas-semester-rollover`
skill covers a whole-course rollover.

## Verification limits

The date scanner reports recognized XML/QTI date fields; inspect any unsupported
New Quizzes payloads or external tools separately. Do not claim complete coverage
when data is absent from the export. The replacement helper edits
`word/document.xml` only (body text, tables and text boxes); inspect headers and
footers separately. Repack checks archive membership and XML integrity, not
whether every content change was approved: compare changed members against the
approved change list.

## Helper scripts

Write these two files verbatim to `$W` before step 1.

### syllabus_tool.py

```python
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
```

### cols2table.py

```python
"""Replace a broken multi-column block from pdf2docx with a borderless table.
Usage (python): rebuild(doc, start_idx, end_idx, columns) where columns = [[line,...],[line,...]]
The first line of each column is bolded (a header). Removes paragraphs start..end inclusive
and their section breaks, inserting the table in their place."""
import copy
from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt

def rebuild(doc, start, end, columns, font_pt=None):
    paras = doc.paragraphs[start:end+1]
    anchor = paras[0]._p
    # reuse run formatting from the first real text run in the block
    tmpl = next((r for p in paras for r in p.runs if r.text.strip()), None)
    rows = max(len(c) for c in columns)
    tbl = doc.add_table(rows=rows, cols=len(columns))
    for ci, col in enumerate(columns):
        for ri in range(rows):
            cell = tbl.cell(ri, ci); cell.text = ''
            txt = col[ri] if ri < len(col) else ''
            run = cell.paragraphs[0].add_run(txt)
            if tmpl is not None:
                run.font.name = tmpl.font.name; run.font.size = tmpl.font.size
            if font_pt: run.font.size = Pt(font_pt)
            run.bold = (ri == 0)
            pf = cell.paragraphs[0].paragraph_format; pf.space_after = Pt(0); pf.space_before = Pt(0)
    # no borders
    tblPr = tbl._tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for e in ('top','left','bottom','right','insideH','insideV'):
        el = OxmlElement(f'w:{e}'); el.set(qn('w:val'), 'nil'); b.append(el)
    tblPr.append(b)
    anchor.addprevious(tbl._tbl)
    # section breaks carried inside the removed paragraphs were creating the columns: drop them
    for p in paras:
        p._p.getparent().remove(p._p)
    return tbl
```