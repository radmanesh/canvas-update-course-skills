# Asking the instructor

Reuse answers already given. Group unresolved questions so the instructor can respond quickly.

## Order

1. **Inputs check** (before inventory): the .imscc, and the source files for
   PDFs (syllabus, schedule, project descriptions, slides). Ask for Google
   Docs/Sheets as downloads.
2. **Calendars** (before propose): old and new term facts, see
   `term_calendar.md`. One message: what you found (with the registrar URL if
   you searched), what you still need.
3. **PDF to source pairing** (after inventory): table from `inventory.md`
   "Attachment PDFs". Ask only about rows that are not `source matched` with
   high overlap, plus any PDF that needs an update but has no source. For each
   of those the answer must be one of: here is the source, keep the PDF as is,
   or here is a replacement PDF.
4. **Cross checks** (after inventory): override-only assignments, assignments
   without due dates, stale Canvas dates far from the term, dates that appear
   only in documents (these are the deadlines Canvas does not know about;
   ask whether any of them should also get a Canvas due date via `--fill`).
5. **Term labels and renames**: "Fa26 -> Sp27, Fall 2026 -> Spring 2027, and
   rename files that contain them?" One question.
6. **Dates**: the bulk. See below.
7. **Times**: "Keep all deadlines at 9:00 AM?" If the class meeting time
   changed, ask for the mapping (`--time-all 09:00=10:30`). Final exam time
   comes from the registrar exam schedule (`--replace` on the time text).
8. **Words around moved breaks**: if a range moved from Thanksgiving to Spring
   break, the word "Thanksgiving" must change too (`--replace`). Ask for the
   exact wording.
9. **Final summary** before apply: `decide.py --status` output, rendered as a
   compact old -> new table. Get an explicit "go".

## Presenting date groups

Batch 4 to 6 groups per message, in chronological order. For each group show:

```
G05  Wed Sep 9, 2026  (Assignment 3 due 9:00 AM; course schedule "Wed. Sept. 9")
  A  Wed Feb 3, 2027   same weekday in week 3            <- recommended
  B  Mon Feb 1, 2027   same class meeting (#6)
  or: another date / keep
```

Always show where the date is used, because that is what lets the instructor
judge it (a module unlock date and a project deadline need different thinking).
Show flags in plain words ("falls on Spring break", "weekend").

If a tappable-choice tool is available, it works well for one to three groups
at a time with options A / B / C / "other date". Otherwise plain text is fine.

Offer the spreadsheet route for long courses: `review.xlsx` has one row per
group with a yellow DECISION column. The instructor fills it without changing IDs, options or the hidden ReviewID sheet and uploads it
back; `decide.py --from-xlsx` reads it. Still show the resulting summary.

## Reading answers

Record exactly what was said, nothing more.

| instructor says | record |
|---|---|
| "A for all of these" (right after you showed G03 to G07) | `--accept-recommended G03,G04,G05,G06,G07` only if A was the recommendation for each, otherwise `--set G03=A G04=A ...` |
| "the recommended ones are fine" (for the batch shown) | `--accept-recommended` with the IDs of THAT batch only |
| "looks good, go ahead" before you showed some groups | not a decision for the unseen groups. Show them. |
| "move the proposal to March 12" | `--set G06=2027-03-12` |
| "Thanksgiving becomes spring break, March 15 to 19" | `--set G08=2027-03-15..2027-03-19` plus `--replace "Thanksgiving" "Spring break" <file>` |
| "leave the January 15 on slide 3 alone, it's an example" | `--set G13=keep` |
| "just do whatever makes sense" | Not a decision. Explain that nothing is changed without their confirmation and offer: accept all recommendations after they read the list, or go through them. If they then say "accept all recommended" having seen the list, use `--accept-recommended all-remaining`. |
| "final is May 11, 1:30 to 3:30" | `--set G11=2027-05-11` and `--replace "8:00a to 10:00a" "1:30p to 3:30p" "src:<syllabus>"` |
| a date outside the new term | `decide.py` rejects it. Ask again; do not "fix" it yourself. |

When `decide.py` prints a WARNING (holiday, weekend, order change, unlock
after due), relay it and ask whether that is intended. Do not change the
decision on your own.

Letters are tied to the current `plan.json`. If `propose.py` is rerun, all
decisions reset and letters can change; show the new list again.
