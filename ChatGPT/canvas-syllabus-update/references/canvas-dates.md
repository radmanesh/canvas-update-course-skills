# Canvas date and description review

Both date commands require the course time zone as `--tz`. Read it from the export first:

```bash
grep -rhoE '<time_zone(_edited)?>[^<]+' "$W/x" --include='*.xml' | sort | uniq -c
```
Pass it as an IANA name (Canvas's "Eastern Time (US & Canada)" is `America/New_York`). If the export has none or several, or it does not fit the university's location, ask the user.

Run the existing helper without reading its implementation:

```bash
python3 "$W/scripts/syllabus_tool.py" dates --work "$W" --old-start YYYY-MM-DD --new-start YYYY-MM-DD --new-end YYYY-MM-DD --closed YYYY-MM-DD..YYYY-MM-DD --old-closed YYYY-MM-DD..YYYY-MM-DD --tz "<course time zone>" --out "$W/dates.csv" > "$W/reports/date-scan.txt"
```
Omit empty break arguments. Inspect the CSV and report once; do not print the full scan again in chat.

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

#### Check due-date mentions in every assignment's text

Read the full instructions/description of every assignment in the export, even
when its structured `due_at` is empty or the date scanner reports no text hits.
Use the manifest/resource relationships to associate each HTML body or XML-embedded
HTML description with its assignment. Decode HTML entities and inspect visible
text across formatting tags; a date can be split across several elements.
The helper's text-date matches are leads, not a complete deadline check.

Look for explicit dates, weekdays, times, and relative deadline wording, such as
"Due October 23 at 11:59 pm", "submit by Friday", "before class", or "end of week 5".
Match each deadline mention to the relevant assignment or subpart and its proposed
Canvas date in course-local time. Include every occurrence needing a change in
the same approval table, with assignment title/identifier, source file, quoted
current wording, proposed wording, and the linked Canvas date row. Preserve
unrelated dates in examples, readings, and historical context. Leave generic
references such as "see Canvas for the due date" unchanged when still accurate.
If text conflicts with Canvas, describes a separate milestone, has different
section deadlines, or has no unambiguous target date, flag it for the user rather
than silently choosing a date. Do not invent a deadline for an undated assignment.

After approval, update all approved deadline mentions in the assignment's actual
HTML or XML-embedded description under `$W/x/`, including repeated mentions in
headings, paragraphs, and tables. Preserve formatting, links, and unrelated
content. Use a replacement scoped to the identified assignment and text nodes;
handle XML escaping and text split by markup without a course-wide replacement.
`apply-dates` updates structured date fields only; perform these text edits
separately after applying the structured dates.

Re-read each edited description and compare every deadline mention with the
approved Canvas date, weekday, time, and related PDF date. Check for leftover
old deadline wording and inspect the diff for unintended changes. Record
assignments with no deadline mentions as checked; report inaccessible or
unsupported descriptions as unverified. Include a concise count of descriptions
checked, updated, and unresolved in the delivery summary.


Before approval, check one or two familiar current dates against course-local time. If evidence shows naive timestamps store local times, use `--naive-local` consistently for scan and apply. Confirm the export timezone; never assume one.

In the shared plan, group fields by item in date order, including current/proposed local dates, flags, reasons, description replacements, and cross-references to PDFs. Final exams use the university's published exam slot, never a week shift. For midterms and other exams give alternatives when holidays/breaks make mapping ambiguous. Unknown values remain unresolved. Duplicate quiz/nested-assignment fields must agree; availability <= due <= lock, and all-day dates must match local due dates.

After explicit approval, populate `dates.csv` approved cells with `YYYY-MM-DD HH:MM`, `YYYY-MM-DD`, or `keep`. Never regenerate over this approved CSV. Apply with the same timezone/naive-local settings:

```bash
python3 "$W/scripts/syllabus_tool.py" apply-dates --work "$W" --plan "$W/dates.csv" --tz "<course time zone>" > "$W/reports/date-apply.txt"
```
The helper checks indexed old values, preserves UTC notation and deadline seconds when hour/minute is unchanged. It changes structured fields only. Apply scoped description edits separately. Rescan into a DIFFERENT CSV and compare actual values to the approved plan; inspect warnings. Save full verification locally and report exceptions plus counts.

The scanner covers recognized XML/QTI fields, not necessarily external tools or unsupported New Quizzes payloads. Record unsupported or missing data as unverified.
