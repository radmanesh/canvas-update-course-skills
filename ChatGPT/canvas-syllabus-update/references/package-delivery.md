# Package and delivery

One repack call with a `--swap` per PDF (the third value is the new name;
omit it to keep the old name):

```bash
python3 "$W/scripts/syllabus_tool.py" repack --work "$W" --orig "$W/course.imscc" \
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
The Canvas date and assignment-description edits from the approved shared plan live in `$W/x/` and are packed in the same
pass.


### 10. Deliver

Provide downloadable links to:
- the updated `.imscc` (approved PDFs, Canvas dates, and required links/metadata changed),
- every new PDF,
- every edited Word file, as separate downloads, so next term starts from
  Word, not from a PDF. They are NOT inside the `.imscc`.

If the session is linked to the user's computer and they want the files in a
folder, commit them there too.

Tell the user how to get it into Canvas:
- **Full package (required when the shared plan changed any date field or assignment text):** Settings > Import
  Course Content > "Canvas Course Export Package", choose the .imscc. Import
  into the new (empty) course shell. Leave "Adjust events and due dates"
  UNCHECKED: the dates are already moved, and checking it shifts them a second
  time. Importing into a course that already has this content overwrites
  matching items.
- **Only the PDFs changed (all Canvas date fields and assignment text stayed unchanged):** in the
  course, Files, upload each new PDF. If they kept the file name, Canvas asks
  to replace the old file, which keeps the Home page and module links working.
  If renamed, the Home page links must be edited by hand, so the full package
  is simpler. Say plainly that uploading only PDFs does NOT carry any Canvas
  date changes.

After import, suggest a spot check in Canvas: open the course Calendar and
the Syllabus page's auto-generated course summary, and compare two or three
items against the approved table.

Also remind them, once and briefly, of what this skill did not touch: PDFs
and other files not linked from Home (unless they added them in scope approval), and
any PDF left unchanged (scanned, or no source). A whole-course rollover is outside this skill’s scope.



Compare changed archive members against the approved change list: archive integrity alone does not prove approval coverage.
