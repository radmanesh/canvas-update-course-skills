# Canvas export (.imscc) anatomy and what the scripts touch

A Canvas "Common Cartridge" export is a zip. Relevant parts:

| path | contains | handled by |
|---|---|---|
| `imsmanifest.xml` | resource list, file hrefs, export timestamp | labels and hrefs rewritten; timestamp left alone |
| `course_settings/course_settings.xml` | title, `start_at`, `conclude_at`, `time_zone_edited` | dates become groups; title relabeled |
| `course_settings/module_meta.xml` | modules, item titles, module `unlock_at` | dates and labels |
| `course_settings/events.xml` | calendar events (`start_at`, `end_at`, HTML description) | fields and description text |
| `course_settings/syllabus.html` | Syllabus page body | text dates, labels, links |
| `course_settings/files_meta.xml` | file metadata, folder info | labels |
| `<hash>/assignment_settings.xml` | `due_at`, `unlock_at`, `lock_at`, `all_day_date`, peer review dates, overrides | all ISO fields |
| `<hash>/*.html` | assignment description | text dates |
| `wiki_content/*.html` | Pages | text dates |
| `<hash>/assessment_meta.xml`, QTI files | Classic Quizzes dates and question text | ISO fields and text |
| `web_resources/...` | uploaded files (PDF, docx, pptx, xlsx, ...) | office files edited in place; PDFs re-rendered from sources |

## Date storage

- Canvas XML stores datetimes in UTC without a suffix (`2026-08-31T14:00:00`).
  With `time_zone_edited = Central Time (US & Canada)` that is 9:00 local in
  CDT. The scripts convert to local, change the DATE, keep the local TIME (or a
  new time the instructor gave), and convert back. This is why a 9:00 deadline
  becomes `15:00` UTC in January (CST) instead of staying `14:00`.
- `all_day_date` is a plain local date and must match the local date of `due_at`.
- Any ISO value in any XML file is inventoried except the manifest timestamp.

## Things Canvas does not do for you

- "Adjust events and due dates" during import only shifts Canvas fields, by
  one fixed day offset or weekday substitution. It never touches PDFs, Word
  files, slides, or dates written in page text. That is the gap this skill
  closes. Because the package produced here already has the new dates, it must
  be imported with that option UNCHECKED or everything shifts twice.
- Importing the same package twice into one course overwrites items with the
  same identifiers. Import once into an empty or sandbox course.
- If a copied course has a missing-submission policy and any due date is in the
  past, Canvas may enter zeros. Every date kept as-is ("keep") in a past term is
  a risk; call it out.

## Known gaps (tell the instructor when they apply)

- **Override-only assignments.** An assignment with
  `only_visible_to_overrides=true` and no override records in the export may be
  visible to nobody after import. The instructor must reassign it in Canvas.
- **New Quizzes** are exported as separate QTI content and their availability
  dates may live outside `assignment_settings.xml`. The inventory lists every
  ISO field it finds; if a quiz the instructor mentions is missing from the
  inventory, say so rather than assuming it has no dates.
- **External tools / LTI** (Turnitin, publisher content, Zoom) keep their own
  dates outside Canvas. List them as manual follow-ups.
- **Announcements** are usually excluded from rollovers; delayed-post dates in
  an export are inventoried like any other field.
- **Images of dates** (a schedule pasted as a screenshot) are invisible to text
  scanning. If a PDF or page looks like it has a schedule but the inventory
  shows no dates, ask.
- **LaTeX** sources: dates written with `~` or macros (`October~16`,
  `\duedate{}`) are not detected. Check the inventory against the rendered PDF.
- **Formula date cells** in spreadsheets are not edited; they recalculate from
  their inputs when the file is opened.

## Source documents for PDFs

PDF text cannot be edited reliably (fonts, kerning, layout, and there is no
way to verify the result matches the author's document). So a PDF that
contains course dates or term labels is only ever updated by editing its
source (docx, pptx, xlsx, rtf, txt, tex, md; convert doc/ppt/xls/odt/odp/ods to docx/pptx/xlsx first) and rendering again:

- docx, pptx, xlsx, rtf, txt: headless LibreOffice
- `.tex`: `latexmk -pdf` inside a copy of the original source folder
- `.md`: pandoc

`inventory.py` matches PDFs to sources by file name (exact, then fuzzy) and
checks that the texts actually agree (word overlap). A low overlap means the
source is probably a different version: ask before using it. Google Docs and
Sheets must be downloaded (File > Download > .docx / .xlsx) first.

Rendering changes layout slightly (fonts available on this machine may differ).
`validate.py` warns when the page count changes; tell the instructor to eyeball
those PDFs.
