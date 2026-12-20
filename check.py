#!/usr/bin/env python3
"""Check that the skills are consistent before packaging. Exit 1 on any problem.

- every Python script parses
- the scripts embedded in the Claude canvas-syllabus-update SKILL.md are
  identical to the ChatGPT files
- `name:` in every SKILL.md matches its folder, which build.sh uses as the
  package name
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FLAVORS = ('Claude', 'ChatGPT')
EMBEDDED = ('syllabus_tool', 'cols2table')


def read(path):
    return path.read_text(encoding='utf-8')


def main():
    errors = []
    for flavor in FLAVORS:
        skills = sorted(p for p in (ROOT / flavor).glob('*') if p.is_dir())
        if not skills:
            errors.append(f'{flavor}/: no skill folders found')
        for skill in skills:
            rel = skill.relative_to(ROOT)
            for script in sorted(skill.glob('scripts/*.py')):
                try:
                    ast.parse(read(script))
                except SyntaxError as e:
                    errors.append(f'{script.relative_to(ROOT)}:{e.lineno}: {e.msg}')
            if not (skill / 'SKILL.md').is_file():
                errors.append(f'{rel}: SKILL.md is missing')
                continue
            m = re.search(r'^name:\s*["\']?([^"\'\s]+)', read(skill / 'SKILL.md'), re.M)
            name = m[1] if m else None
            if name != skill.name:
                errors.append(f'{rel}/SKILL.md: name is {name!r}, folder is {skill.name!r}')

    claude = ROOT / 'Claude/canvas-syllabus-update/SKILL.md'
    text = read(claude) if claude.is_file() else ''
    blocks = {b.strip() for b in re.findall(r'^```python\n(.*?)^```', text, re.M | re.S)}
    for n in EMBEDDED:
        script = ROOT / f'ChatGPT/canvas-syllabus-update/scripts/{n}.py'
        if not script.is_file():
            errors.append(f'{script.relative_to(ROOT)}: missing')
        elif read(script).strip() not in blocks:
            errors.append(f'{n}.py: the Claude and ChatGPT copies differ')

    for e in errors:
        print('ERROR', e)
    print(f'Errors: {len(errors)}')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
