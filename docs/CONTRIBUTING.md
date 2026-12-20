# Contributing

This repo holds two skills, each in a Claude and a ChatGPT version. The
[README](../README.md) explains what they do and how the versions differ.

## Setup

You need Python 3.10+, LibreOffice and poppler.

```bash
python3 -m venv ~/.venvs/canvas-skills && source ~/.venvs/canvas-skills/bin/activate
pip install lxml python-docx pdf2docx openpyxl

# macOS
brew install poppler && brew install --cask libreoffice
# Debian/Ubuntu
sudo apt install poppler-utils libreoffice
```

`canvas-semester-rollover` also needs `latexmk` for `.tex` sources and
`pandoc` for `.md` sources. `build.sh` needs `zip`.

## Where things are

`SKILL.md` is the product, not just documentation: the assistant follows it and
runs the commands in it. A wrong option or path there breaks the skill.

| What | Where |
|---|---|
| Instructions the assistant follows | `<Claude or ChatGPT>/<skill>/SKILL.md` |
| Detail read only when needed | `<skill>/references/` |
| Python helpers | `<skill>/scripts/` |
| ChatGPT display name and starter prompt | `ChatGPT/<skill>/agents/openai.yaml` |
| Checks and packaging | `check.py`, `build.sh`, `.github/workflows/release.yml` |

## Scripts

<!-- AUTO-GENERATED from build.sh, check.py, the script docstrings and argument parsers -->

| Command | Purpose |
|---|---|
| `python3 check.py` | Check the skills are consistent; exits 1 on any problem |
| `bash build.sh` | Delete `dist/` and build one `.skill` package per skill folder |

`canvas-syllabus-update`

| Script | Purpose |
|---|---|
| `syllabus_tool.py` | `find`, `home`, `to-docx`, `replace`, `render`, `dates`, `apply-dates`, `repack` |
| `cols2table.py` | Replace a broken multi-column block from pdf2docx with a borderless table |
| `batch_replace.py` (ChatGPT only) | Apply an approved JSON replacement plan to one Word file |

`canvas-semester-rollover`

| Script | Purpose |
|---|---|
| `make_term.py` | Step 0: write a term calendar from confirmed facts |
| `inventory.py` | Step 1: find every date and term label |
| `propose.py` | Step 2: turn the inventory and two calendars into a review plan |
| `decide.py` | Step 3: record the instructor's decisions |
| `apply.py` | Step 4: write the new course package |
| `validate.py` | Step 5: check the output; exits 1 on any error |
| `common.py`, `textio.py` | Shared date detection and file reading |

<!-- /AUTO-GENERATED -->

## Rules for changes

- **Dates belong to the instructor.** Never remove an approval step, or let a
  skill guess a date, calendar or university.
- **Keep the copies of `syllabus_tool.py` and `cols2table.py` identical.** The
  Claude version embeds them in `SKILL.md`; the ChatGPT version has them in
  `scripts/`. Change both; `check.py` fails if they differ.
- **Change both versions of `canvas-semester-rollover` when the change applies
  to both.** Its scripts differ on purpose: the ChatGPT ones have stricter
  input checks. Port the change; do not copy the file over.
- **Keep `name:` in `SKILL.md` the same as the folder name.** `build.sh` names
  the package after the folder; `check.py` fails if the two differ.
- **Update the README** when a skill's behavior or requirements change.
- **Do not commit course exports.** They can hold student or instructor
  information.

## Testing

There is no automated test suite, linter or pre-commit hook. The release
workflow runs `check.py`, but nothing runs on pull requests, so run these by
hand from the repo root.

1. Run `python3 check.py`. It checks that the scripts parse, the embedded
   copies match, and each skill name matches its folder.
2. Build the packages: `bash build.sh`.
3. Install the changed package and run it on a copy of a real course export.
   For calendar changes, also try a university with several campuses and one
   outside the US.
4. Import the result into an empty Canvas course with "Adjust events and due
   dates" unchecked, and compare a few dates with the approved table.

If you add automated tests, use a small made-up course, not a real export.

## Pull request checklist

- [ ] `check.py` reports `Errors: 0` and `build.sh` finishes
- [ ] The change is in both versions, or the PR says why not
- [ ] Commands shown in `SKILL.md` and `references/` match the script options
- [ ] README updated if behavior or requirements changed
- [ ] The PR says what was tested by hand
- [ ] No course files or personal information

Contributions are covered by the repo's [GPL-3.0 license](../LICENSE).
Releases are described in the [runbook](RUNBOOK.md).
