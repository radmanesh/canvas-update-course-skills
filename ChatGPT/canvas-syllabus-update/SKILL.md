---
name: canvas-syllabus-update
description: Update any university's Canvas .imscc for a new term, including Home-linked PDFs, editable Word sources, Canvas dates, and assignment-text deadlines, using the university's official academic calendar (found online from the university's name) and an approved shared change plan.
---

# Canvas term update

Deliver an updated `.imscc`, every updated Home-linked PDF, and each editable Word source separately. Keep all corresponding Canvas, description, and PDF dates consistent. Other course files are outside scope unless explicitly added.

## Efficient execution

- Prefer original Word sources or the Word files delivered last term. Ask once for missing sources; PDF conversion is the fallback.
- Use the bundled scripts rather than reimplementing them or loading their source. Read only the relevant reference when its stage is reached.
- Create a dedicated absolute work directory `W`, copy the export to `W/course.imscc`, and copy bundled scripts to `W/scripts/`. Never alter the upload. Keep docs, plans, reports, and progress outside `W/x/`.
- Check existing runtimes once: Python 3.10+, lxml, python-docx, LibreOffice, Poppler; pdf2docx only if conversion is needed. Missing dependencies belong in an isolated environment, not system packages.
- Save full command output under `W/reports/`; inspect errors and relevant results, and show concise counts/exceptions in chat. Do not repeatedly print full document text or unchanged tables. Compact output must not hide unverified content.
- Maintain `W/state.json`: source paths and SHA-256 hashes, university and campus, target term, timezone/naive-local setting, approved PDF scope, calendar URLs/facts, plan path, exact user approval and covered row IDs, completed stages, description coverage, unresolved issues, and output paths. Update after each stage/approval. On resume read this plus needed plan rows; reuse unchanged conversions/scans. Invalidate affected stages when input hashes or approved dates change. Saved state is evidence of recorded approval, never permission to invent it.

## Approval policy: three combined checkpoints

1. **Scope, sources, calendar:** confirm selected PDFs, editable sources, university, target term, official calendar and class meeting details together where possible. Ask missing blocking facts early. Read-only discovery and conversion in the work folder may precede confirmation.
2. **Complete change plan:** obtain explicit approval of the full shared plan before applying semantic edits. Give stable IDs to every structured date, text replacement, conversion repair, and filename change; cross-reference repeated occurrences instead of asking separately for the same decision. Record exact authorization. Ambiguous replies require clarification; unresolved `?` rows need their own answers. `keep` is valid. New findings require approval only for affected rows; do not restart settled decisions.
3. **Final previews:** deliver all updated PDFs together and obtain explicit approval before repacking. Include filename choices here if they were not already settled. If dates change, update all linked occurrences and reverify affected artifacts.

User instructions may authorize a different approval arrangement. Never silently choose ambiguous deadlines or rewrite policies. Pure conversion/layout repairs restoring the source must be listed in the plan. There is no separate gate for each PDF or each filename.

## 1. Discover and establish sources

Run once (find RESETS `W/x/`; never rerun after edits):

```bash
python3 "$W/scripts/syllabus_tool.py" find --imscc "$W/course.imscc" --work "$W"
python3 "$W/scripts/syllabus_tool.py" home --work "$W"
```

List all Home-linked PDFs and link locations, and separately flag old-term PDFs elsewhere for optional inclusion. Assign short tags. For wiki Home with no marked front page, ask which candidate and use `home --page wiki_content/<file>.html`. Syllabus Home scans syllabus.html; modules Home includes module PDFs. Assignments/feed Home requires clarification of the intended page/module.

Inspect Creator/Producer and text coverage. Ask once for original .docx files or permission to convert; for PowerPoint/LaTeX sources or scanned PDFs ask for an editable source or leave unchanged with a stated limitation. Do not promise faithful Word conversion from those formats.

Use `W/docs/` for one Word source per PDF. If converting, read [conversion.md](references/conversion.md). For supplied Word sources, render against the original PDF and inspect differences. Baselines must have matching page counts and no unexplained text loss; record repairs/differences for approval. Inspect all rendered pages. Conversion failure beyond repair requires a better source.

## 2. Establish the calendar

Ask for the university's name (and the campus, if it has several) and the target term, unless already stated. Do not guess the university from the export, a file name or an email address; if the name fits more than one institution, ask which is meant.

Then find the calendar with web search, without asking the user for a link first: search `<university> academic calendar <term year>` and `<university> final exam schedule <term year>`. Use only pages or PDFs published by the university itself, and check that the domain belongs to it (many outside the US do not use `.edu`). Aggregator sites are not acceptable. Read the dates on the page itself, not in search snippets, and follow the site's links rather than guessing URLs. Match the academic year, campus, program (law, medicine and online programs often differ) and term type (semester, quarter, part-of-term session); if several calendars could apply, ask which one.

Retrieve new-term first/last class days, holidays/breaks, final-exam week and this class's final slot; retrieve old-term first day and breaks too. Cache sources/facts for this run. Never infer an unpublished final slot from another term; if the university publishes no central exam schedule, ask for the slot.

If web search is unavailable, the site cannot be read, or the calendar is unpublished, name the missing facts and ask for the official link, the calendar PDF, or the dates. Never substitute a guess or another year's dates.

Confirm university and campus, meeting days/time/room and calendar facts with source URLs at checkpoint 1. Carry unresolved values into the plan, never fabricate them.

## 3. Build one shared plan

Read [canvas-dates.md](references/canvas-dates.md) for scanning, full assignment-description review, timezone checks and applying dates. Review EVERY assignment's full visible description, even undated assignments and scanner misses; record checked/no deadline, updated, unresolved or unsupported. Regex hits are leads, not complete coverage. Preserve historical/example dates and generic “see Canvas” references.

Maintain `W/change-plan.csv` (or JSON) as the authoritative cross-artifact plan: stable ID, item, source/location, current value, proposed value, reason/source, linked date IDs, status, approved value. Keep `dates.csv` as the helper's execution format; its approved values must derive from this plan. Store full old/new text and all occurrences locally. Present the complete review table once, grouped by Canvas item and PDF; show only changed rows on revisions.

Extract each PDF with `pdftotext -layout`. Include term labels, dates and week tables, exam sentence, meeting/office hours, personnel/contact/Zoom changes needing confirmation, pre-existing weekday/year errors, and conversion repairs. Flag annual university policy boilerplate for review; do not rewrite without approved text. Unknown values get `?`; unchanged choices get `keep`. Explain holidays, weekends, breaks, outside-term dates, and ambiguous mappings with alternatives. PDF dates use linked Canvas plan IDs; expose old or new cross-source conflicts for resolution. Propose term-bearing filename updates now, including link/title updates.

Obtain checkpoint 2 for all rows before applying edits. Scope every description edit to its assignment and text nodes, including text split across markup; preserve XML escaping, formatting and links. Do not use course-wide text replacement.

## 4. Apply and verify

Apply structured dates once using the approved CSV; apply approved description edits separately. For Word edits, read [batch-edits.md](references/batch-edits.md) and use `batch_replace.py` with one approved batch per document. It validates input hashes and exact occurrence counts, stages all rows, then replaces the document. Use scoped manual Word XML edits for unsupported headers/footers/text boxes or new paragraphs, with approved wording and matching formatting.

Render each final Word file once against its original PDF:

```bash
python3 "$W/scripts/syllabus_tool.py" render --docx "$W/docs/source.docx" --out "$W/docs/new.pdf" --ref "$W/x/web_resources/original.pdf" > "$W/reports/render.txt"
```

Use distinct report names for multiple documents. Inspect every final page. Check full text differences against approved rows, page counts/layout, weekday/date agreement, and headers/footers/text boxes. The helper's printed word diff is truncated; for complete comparisons generate a full diff using its `word_diff` function with a sufficiently large limit and save it locally. Do not treat truncated output as full verification. Unexplained differences or weekday mismatches block delivery until resolved; request input only if a new content decision is required.

Rescan dates into a separate verification file; compare actual dates, linked fields, all-day dates, every edited description occurrence, and PDF dates with the approved plan. Re-read edited descriptions; check stale wording and unrelated changes. Retain full description coverage and unresolved counts. Rerender/recheck only artifacts affected by corrections; never omit initial full coverage.

At checkpoint 3 show final PDFs and a compact changes-applied summary linked to the saved full plan. Reuse filename approvals already recorded.

## 5. Package and deliver

Read [package-delivery.md](references/package-delivery.md). Repack once with all approved swaps. Require `errors: 0`, compare changed members to the plan, and keep Word/work files out of the archive. Deliver the .imscc, PDFs, and Word files separately using actual host download links. Report descriptions checked/updated/unresolved and excluded/unsupported content. Include Canvas import instructions, keep “Adjust events and due dates” unchecked, and suggest a Calendar/course-summary spot check.
