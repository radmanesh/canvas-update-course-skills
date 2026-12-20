# PDF conversion (only when an original Word file is unavailable)

## Convert and check fidelity

One Word file per PDF, in `$W/docs/`, named after the PDF:

```bash
mkdir -p "$W/docs"
python3 "$W/scripts/syllabus_tool.py" to-docx --pdf "$W/x/<pdf href>" --out "$W/docs/<pdf stem>.docx"
```

It runs pdf2docx, repairs hyperlinks that pdf2docx nests inside runs (these
make LibreOffice silently drop text), renders a round-trip PDF, and reports:
page count old vs round trip, word-level text differences, weekday/date
mismatches already in the original, and multi-column sections.

Then look at it: `pdftoppm -r 50 -png` both PDFs and view the page images
with an available image-viewing tool. Common breakages and fixes:

| Symptom | Fix |
|---|---|
| Side-by-side block (grading weights for two sections, two-column lists) collapses or spills to an extra page; tool warns about multi-column sections | Rebuild that block with `cols2table.rebuild()` (below), taking column contents from `pdftotext -layout` of the original |
| Missing space where a line wrapped ("reason.The") | Tool shows it as a text difference; it is a conversion artefact, include it in the approved batch before fixing it (it restores the original text, so list it as a "conversion repair" in the table) |
| Font substituted (Calibri to Carlito) | Metric compatible, usually fine; mention it only if layout shifts |
| Tables or headers badly broken beyond repair | Stop and ask the user for the original .docx |

Do not continue until every round trip has the same page count and no text
differences except ones you will list as conversion repairs. Keep all work
files (`.docx`, `.roundtrip.pdf`) in `$W/docs/`, never inside `$W/x/`.

`cols2table` usage (indices are paragraph indices from python-docx; include
the empty section-break paragraphs just before and after the block):

```python
import sys; sys.path.insert(0, W + "/scripts")
from docx import Document
from cols2table import rebuild
d = Document(f'{W}/docs/<pdf stem>.docx')
i = next(k for k, p in enumerate(d.paragraphs) if p.text.startswith('4383 students'))
rebuild(d, i - 1, i + 3, [[...col 1 lines...], [...col 2 lines...]])
d.save(f'{W}/docs/<pdf stem>.docx')
```

