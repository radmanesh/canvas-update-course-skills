"""Replace a broken multi-column block from pdf2docx with a borderless table.
Usage (python): rebuild(doc, start_idx, end_idx, columns) where columns = [[line,...],[line,...]]
The first line of each column is bolded (a header). Removes paragraphs start..end inclusive
and their section breaks, inserting the table in their place."""
import copy
from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt

def rebuild(doc, start, end, columns, font_pt=None):
    paras = doc.paragraphs[start:end+1]
    anchor = paras[0]._p
    # reuse run formatting from the first real text run in the block
    tmpl = next((r for p in paras for r in p.runs if r.text.strip()), None)
    rows = max(len(c) for c in columns)
    tbl = doc.add_table(rows=rows, cols=len(columns))
    for ci, col in enumerate(columns):
        for ri in range(rows):
            cell = tbl.cell(ri, ci); cell.text = ''
            txt = col[ri] if ri < len(col) else ''
            run = cell.paragraphs[0].add_run(txt)
            if tmpl is not None:
                run.font.name = tmpl.font.name; run.font.size = tmpl.font.size
            if font_pt: run.font.size = Pt(font_pt)
            run.bold = (ri == 0)
            pf = cell.paragraphs[0].paragraph_format; pf.space_after = Pt(0); pf.space_before = Pt(0)
    # no borders
    tblPr = tbl._tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for e in ('top','left','bottom','right','insideH','insideV'):
        el = OxmlElement(f'w:{e}'); el.set(qn('w:val'), 'nil'); b.append(el)
    tblPr.append(b)
    anchor.addprevious(tbl._tbl)
    # section breaks carried inside the removed paragraphs were creating the columns: drop them
    for p in paras:
        p._p.getparent().remove(p._p)
    return tbl
