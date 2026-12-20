# canvas-update-course-skills

Four AI skills that move a Canvas LMS course to a new semester: two skills,
each in a version for Claude and a version for ChatGPT. All of them start from
a Canvas course export (`.imscc`), propose new dates, and write a date only
after the instructor approves it.

Both skills work with any university's calendar. `canvas-syllabus-update` asks
for your university's name and finds its official academic calendar and final
exam schedule online; you confirm the dates before they are used.

## Download

Get the skills from the [latest release](https://github.com/radmanesh/canvas-update-course-skills/releases/latest).
Take the file ending in `-claude.skill` for Claude, or `-chatgpt.skill` for ChatGPT.

## Layout

```
canvas-update-course-skills/
├── LICENSE
├── README.md
├── docs/                             CONTRIBUTING.md, RUNBOOK.md
├── Claude/
│   ├── canvas-semester-rollover/     SKILL.md, scripts/, references/
│   └── canvas-syllabus-update/       SKILL.md (helper scripts embedded)
└── ChatGPT/
    ├── canvas-semester-rollover/     SKILL.md, scripts/, references/, agents/openai.yaml
    └── canvas-syllabus-update/       SKILL.md, scripts/, references/, agents/openai.yaml
```

Use the folder that matches your assistant. The two versions of a skill are
not copies of each other; see "Claude and ChatGPT versions" below.

## The two skills

| | `canvas-syllabus-update` | `canvas-semester-rollover` |
|---|---|---|
| Scope | PDFs linked from the course Home page, plus Canvas assignment, quiz and exam dates | The whole course: every Canvas date, dates in page text, and dates in attached documents |
| PDFs | Edits a Word file for each PDF and renders a new PDF; can convert the PDF to Word itself when no source exists | Edits the original source file (docx, pptx, xlsx, tex, md) and renders the PDF; a PDF with no source is kept or replaced |
| Calendar | Asks for the university's name, then finds its official calendar online; confirmed by the instructor | The university registrar's calendar for both terms, confirmed by the instructor |
| Date proposals | One week-aligned date per item (same week, same weekday), with alternatives around breaks | Several options per date (same weekday, same class meeting, same fraction of term), each flagged |
| Checks | Word diff of each new PDF against the old one; package compared with the original export | Independent `validate.py` pass that must report `Errors: 0` |

* Use `canvas-syllabus-update` when you want the syllabus and Home page
documents fixed.
* Use `canvas-semester-rollover` when you have the source
files and want the whole course moved.

## Claude and ChatGPT versions

Each skill comes in a Claude version and a ChatGPT version. Use the one for
the assistant you work with: each is written for how that assistant works, so
the two are not interchangeable.

| You use | Download the file ending in | Source folder |
|---|---|---|
| Claude | `-claude.skill` | `Claude/` |
| ChatGPT | `-chatgpt.skill` | `ChatGPT/` |

**The same in both versions:**

- The job: the same course export in, the same updated `.imscc` and documents
  out.
- The main rule: no date is written until the instructor approves it.
- The calendar: taken from the university's official site and confirmed by
  the instructor.
- The core code: `syllabus_tool.py` and `cols2table.py` are identical, and both
  versions of `canvas-semester-rollover` follow the same steps with the same
  eight scripts.

**How they differ:**

- **Instructions.** The Claude versions are written for Claude's tools, such
  as questions with clickable choices (where available) and sending files into
  the chat. The ChatGPT versions
  are written for ChatGPT, give download links, and include
  `agents/openai.yaml` with the name and starter prompt ChatGPT shows.
- **Approvals (`canvas-syllabus-update`).** Claude asks you at seven separate
  points, with one table per PDF. ChatGPT combines them into three checkpoints
  with one shared change plan, so you answer fewer, larger questions.
- **Safeguards.** The ChatGPT versions add more checks: a
  `canvas-syllabus-update` run can be resumed, Word edits are applied in
  verified batches, and the `canvas-semester-rollover` scripts refuse unsafe
  input and never overwrite existing folders.
- **Python.** The ChatGPT versions need Python 3.10 or later.

The tables below list the differences in detail.

### Details: `canvas-syllabus-update`

| | Claude | ChatGPT |
|---|---|---|
| Files | One `SKILL.md` with two helper scripts embedded in it | `SKILL.md`, three scripts, four reference files, `agents/openai.yaml` |
| Approval | Seven approval gates, one change table per PDF plus one for Canvas | Three combined checkpoints: scope and calendar, one shared change plan, final previews |
| PDF source | Asks for the original Word file, otherwise converts the PDF | Prefers original Word files; PDF conversion is the fallback |
| Word edits | One `replace` call per approved row | `batch_replace.py`: one approved batch per document, checked by file hash and occurrence counts |
| Assignment text | Lists dates found in descriptions for a text edit | Reviews the full description of every assignment and records the result |
| Resume | None | Keeps `state.json` so a run can be resumed |

`syllabus_tool.py` and `cols2table.py` are identical in both versions.

### Details: `canvas-semester-rollover`

Both versions have the same workflow, the same three reference files and the
same eight scripts. The ChatGPT version changes six of the scripts and adds:

- a "Run in ChatGPT" section (where to find the bundled scripts, separate
  work folders, what to do without code execution) and `agents/openai.yaml`;
- stricter input handling in the scripts: unsafe or duplicate archive entries
  are refused, an existing work or output folder is never overwritten, and
  symlinked sources and rename conflicts stop the run;
- a `ReviewID` check so an outdated `review.xlsx` is rejected;
- timestamp handling that keeps fractional seconds and the original UTC
  notation;
- `latexmk` run with `-norc -no-shell-escape`, and a failed PDF text
  extraction reported as an error.

## Requirements

Python 3 (3.10+ for the ChatGPT versions) with `lxml`, LibreOffice (`soffice`)
and poppler (`pdftotext`, `pdfinfo`, `pdftoppm`). `canvas-syllabus-update`
also needs `python-docx`, plus `pdf2docx` when a PDF has to be converted.
`canvas-semester-rollover` needs `openpyxl`, plus `latexmk` for `.tex`
sources and `pandoc` for `.md` sources.

Turn on web search in your assistant so the skills can look up the university
calendar. Without it, they ask you for the calendar link, PDF or dates.

## Importing the result into Canvas

Import the new `.imscc` into an empty course shell with **"Adjust events and
due dates" unchecked**. The dates are already moved; checking it moves them
twice.

## License

canvas-update-course-skills
Copyright (C) 2026 Arman Radmanesh

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, version 3.

This program is distributed in the hope that it will be useful, but WITHOUT
ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
FOR A PARTICULAR PURPOSE. See the [LICENSE](LICENSE) file for the full text.
