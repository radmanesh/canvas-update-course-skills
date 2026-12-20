# Batched Word edits

Prepare one JSON plan per Word file after shared-plan approval. Preserve an unedited source copy. The source SHA-256 must match the exact current Word file. `approval_ref` identifies the saved user approval and shared-plan row; it is not authorization by itself. Do not set `approved` without actual approval.

```json
{
  "source_sha256": "<SHA-256 of the current Word file>",
  "edits": [
    {"id": "S1", "old": "Fall 2024", "new": "Spring 2027", "expected_count": 2,
     "approved": true, "approval_ref": "state.json checkpoint-2 / S1"}
  ]
}
```

Run:

```bash
python3 "$W/scripts/batch_replace.py" --docx "$W/docs/syllabus.docx" --plan "$W/syllabus-edits.json" --report "$W/reports/syllabus-edits.json"
```

Rows run sequentially in memory; exact occurrence counts refer to the document after preceding rows. All rows must pass before the original is replaced. Matching spans formatting runs and retains the first matched character's formatting. Inserted text is not recursively matched. A stale hash blocks accidental reapplication. Keep rows non-overlapping where possible.

By default a row matches every occurrence in document-body paragraphs and tables. For different replacements of identical text in different places, use `paragraph_indices: [0, 12]` to scope it, with the exact expected count within that scope. Indices are zero-based `word/document.xml` `.//w:p` order, including table paragraphs (NOT python-docx `Document.paragraphs` indices). Verify contextual text before selecting indices. Headers, footers and text boxes require separately scoped edits/inspection; this helper skips text boxes. Do not silently expand to those parts.

A hash/count mismatch is an inspection task: examine the exact paragraph and adjust the plan only if the approved meaning/location is unchanged. New content decisions require approval. Do not retry by dropping expected counts or replacing broadly. Keep full row reports locally and summarize successes plus failures. Resume using the recorded output hash; do not blindly rerun an applied batch.
