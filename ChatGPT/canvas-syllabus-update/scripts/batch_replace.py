#!/usr/bin/env python3
"""Apply a hash-bound, explicitly approved JSON replacement plan to one DOCX."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile
from lxml import etree

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'w': W}

def apply(docx, plan):
    data = docx.read_bytes()
    if hashlib.sha256(data).hexdigest() != plan['source_sha256']:
        raise ValueError('source hash changed; rebuild/review the affected batch')
    rows = plan['edits']
    if not rows or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('need nonempty edits with unique IDs')
    with zipfile.ZipFile(docx) as archive:
        root = etree.fromstring(archive.read('word/document.xml'))
        paragraphs = root.findall('.//w:p', NS)
        counts = []
        for row in rows:
            if row.get('approved') is not True or not row.get('approval_ref'):
                raise ValueError(f"{row['id']}: missing explicit approval record")
            old, new = row['old'], row['new']
            if not old or not isinstance(new, str) or old == new:
                raise ValueError(f"{row['id']}: invalid/no-op replacement")
            expected = row['expected_count']
            if type(expected) is not int or expected < 1:
                raise ValueError('expected_count must be a positive integer')
            selected = paragraphs
            if 'paragraph_indices' in row:
                indices = row['paragraph_indices']
                if len(set(indices)) != len(indices) or any(type(i) is not int or i < 0 or i >= len(paragraphs) for i in indices):
                    raise ValueError('invalid paragraph indices')
                selected = [paragraphs[i] for i in indices]
            matches = []
            for paragraph in selected:
                # Text boxes are deliberately outside this body/table helper's coverage.
                if paragraph.xpath('ancestor::w:txbxContent', namespaces=NS):
                    continue
                nodes = [t for t in paragraph.findall('.//w:t', NS)
                         if t.xpath('ancestor::w:p[1]', namespaces=NS)[0] is paragraph]
                text = ''.join(t.text or '' for t in nodes)
                starts, pos = [], 0
                while True:
                    pos = text.find(old, pos)
                    if pos < 0: break
                    starts.append(pos); pos += len(old)
                if starts: matches.append((nodes, starts))
            total = sum(len(starts) for _, starts in matches)
            if total != expected:
                raise ValueError(f"{row['id']}: expected {expected} occurrences, found {total}; document unchanged")
            for nodes, starts in matches:
                spans, offset = [], 0
                for node in nodes:
                    length = len(node.text or '')
                    spans.append((node, offset, offset + length)); offset += length
                # Right-to-left replacements preserve original offsets and avoid rematching inserted text.
                for start in reversed(starts):
                    end, first = start + len(old), True
                    for node, left, right in spans:
                        if right <= start or left >= end: continue
                        text = node.text or ''
                        a, b = max(start, left)-left, min(end, right)-left
                        node.text = text[:a] + (new if first else '') + text[b:]
                        node.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                        first = False
            counts.append({'id': row['id'], 'replacements': total})
        fd, temporary = tempfile.mkstemp(prefix=docx.name + '.', suffix='.tmp', dir=docx.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as out:
                for item in archive.infolist():
                    out.writestr(item, etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
                                 if item.filename == 'word/document.xml' else archive.read(item.filename))
            os.replace(temporary, docx)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
    return {'document': str(docx), 'rows_applied': len(counts), 'replacements': sum(c['replacements'] for c in counts), 'rows': counts,
            'output_sha256': hashlib.sha256(docx.read_bytes()).hexdigest()}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docx', required=True, type=Path)
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    try:
        # Check the report location before editing.
        args.report.parent.mkdir(parents=True, exist_ok=True)
        if args.report.resolve() in (args.docx.resolve(), args.plan.resolve()):
            raise ValueError('report must not overwrite source or plan')
        result = apply(args.docx, json.loads(args.plan.read_text()))
        args.report.write_text(json.dumps(result, indent=2) + '\n')
        print(f"Applied {result['rows_applied']} approved rows / {result['replacements']} replacements; report: {args.report}")
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f'ERROR: {exc}\n')
