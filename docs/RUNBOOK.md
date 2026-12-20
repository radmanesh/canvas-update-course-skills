# Runbook

How to release the skills, and what to do when something goes wrong. Nothing
here runs as a service, so there are no health checks, monitoring or alerts: a
release is a set of `.skill` files on GitHub.

## Release

Pushing a tag that starts with `v` runs `.github/workflows/release.yml`, which
runs `check.py`, then `build.sh`, and publishes everything in `dist/` as a GitHub release.

As of 2026-12-20 this workflow has never run: the v1.0.0 tag is older than the
workflow file. Watch the first run closely, and remove this note once it works.
If it fails, publish by hand from a clean checkout of the tag:

```bash
python3 check.py && bash build.sh
gh release create v1.1.0 dist/*.skill --generate-notes
```

1. Run the checks in [CONTRIBUTING.md](CONTRIBUTING.md#testing), including a
   run on a real course export.
2. Commit and push everything to `main`. The release is built from the tagged
   commit, not from your local files or your local `dist/`.

   ```bash
   git status --short        # should print nothing
   git push origin main
   ```

3. Tag that commit and push the tag:

   ```bash
   git tag v1.1.0
   git push origin v1.1.0
   ```

4. Check the result:

   ```bash
   gh run list --workflow release.yml --limit 1
   gh release view v1.1.0
   ```

   Expect one package per skill and version, four in total:
   `canvas-syllabus-update` and `canvas-semester-rollover`, each ending in
   `-claude.skill` and `-chatgpt.skill`.
5. Download one package and install it as a final check.

If a skill was renamed, say so in the release notes: installing the new name
does not remove the old one. `ou-canvas-syllabus-update` from v1.0.0 is now
`canvas-syllabus-update`.

## Roll back

Users keep the version they installed, so tell anyone affected by a serious
fault, such as wrong dates.

Make the last good release the one that "latest release" links to:

```bash
gh release edit v1.0.0 --latest
```

Then fix the problem and release a new version. Do not move or reuse a
published tag: people could hold different files under the same version.

To withdraw a release completely (this cannot be undone):

```bash
gh release delete v1.1.0 --cleanup-tag
```

## Release problems

| Problem | Likely cause | Fix |
|---|---|---|
| Pushing the tag starts no workflow | The tag does not start with `v`, or the tagged commit does not contain `release.yml` | Tag a newer commit with a new version |
| The `check.py` step fails | Script copies differ, a skill name does not match its folder, or a script does not parse | Nothing was published. Fix the listed errors on `main` and tag the new commit with a new version |
| `gh release create` says the release exists | That tag was already released | Use a new version |
| `gh release create` is refused permission | Repo or organization settings limit the workflow token | Allow the `contents: write` permission the workflow asks for |
| A package is missing or has the wrong name | `build.sh` uses folder names under `Claude/` and `ChatGPT/` | Fix the folder name and release again |
| The skill appears under an old name | `name:` in `SKILL.md` does not match the folder | Correct it and release again |

## Problems users report

| Message or symptom | Meaning | What to do |
|---|---|---|
| `the following arguments are required: --tz` | No course time zone was given | Pass the IANA name, e.g. `America/New_York` |
| Every time is off by the same number of hours | Wrong `--tz`, or the export stores local times | Correct `--tz`, or use `--naive-local` for both `dates` and `apply-dates` |
| ``file changed ... rerun `dates` `` | The course files changed after the scan | Run `dates` again and have the new table approved |
| `NOT FOUND` from `replace` | The text differs slightly (dash, line break, special space) | Copy the exact text from the Word file |
| `WEEKDAY MISMATCH` | A weekday and date in the PDF disagree | Ask the instructor which is right; do not deliver until settled |
| `errors:` above 0 from `repack`, or `Errors:` above 0 from `validate.py` | The new package failed its checks | Do not import it; fix the listed errors and run again |
| `render failed` | LibreOffice did not produce a PDF | Check that `soffice` runs and read the message after it |
| The calendar is not found | Web search is off, the site is blocked, or the calendar is unpublished | Give the skill the official link, PDF or dates |
| Canvas dates moved twice | "Adjust events and due dates" was checked at import | Import again into an empty course with it unchecked |

The original export is never changed, so a failed run can always be started
again from it.

## Getting help

Open an issue at
<https://github.com/radmanesh/canvas-update-course-skills/issues>. Give the
skill, version, assistant and message. Do not attach a course export; it may
hold personal information.
