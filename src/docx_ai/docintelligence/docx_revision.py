"""Nuova versione di un DOCX a partire dal testo modificato.

Il testo mostrato all'utente e' quello di ``docx_parser.extract_text``: prima i paragrafi,
poi le righe delle tabelle ("cella | cella"). Le righe vecchie e nuove vengono allineate e si
toccano solo i punti cambiati, cosi' stili, tabelle e immagini restano al loro posto.
"""

from __future__ import annotations

import copy
import difflib
from typing import Any, Dict, List, Tuple

CELL_SEP = " | "


def _run_has_text_only(run: Any) -> bool:
    return not any(el.tag.rsplit("}", 1)[-1] in ("drawing", "pict", "object", "fldChar", "instrText")
                   for el in run._r.iter())


def set_paragraph_text(p: Any, new: str) -> None:
    """Cambia solo la parte diversa del paragrafo: grassetti e colori del resto non si perdono."""
    from docx.oxml.ns import qn
    runs = [r for r in p.runs if _run_has_text_only(r)]
    old = "".join(r.text for r in runs)
    if old != p.text:  # collegamenti: il loro testo diventa testo normale
        for link in list(p._p.iter(qn("w:hyperlink"))):
            link.getparent().remove(link)
        old = "".join(r.text for r in runs)
    if not runs:
        p.add_run(new)
        return
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    tail = 0
    while tail < min(len(old), len(new)) - start and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    end, insert = len(old) - tail, new[start:len(new) - tail]
    pos, placed = 0, False
    for run in runs:
        text = run.text
        a, b = pos, pos + len(text)
        pos = b
        if b < start or a > end or (placed and a >= end) or (b == start and run is not runs[-1] and b < end):
            continue
        keep_left, keep_right = text[:max(0, start - a)], text[max(0, end - a):] if end < b else ""
        middle = "" if placed else insert
        placed = True
        if keep_left + middle + keep_right != text:
            run.text = keep_left + middle + keep_right


def _insert_after(element: Any, model: Any, text: str) -> Any:
    """Paragrafo nuovo dopo ``element`` con lo stesso stile di ``model``."""
    from docx.oxml import OxmlElement
    from docx.text.paragraph import Paragraph
    new = OxmlElement("w:p")
    if model is not None and model._p.pPr is not None:
        new.append(copy.deepcopy(model._p.pPr))
    element.addnext(new)
    p = Paragraph(new, model._parent if model is not None else None)
    run = p.add_run(text)
    source = next((r for r in model.runs if r.text.strip()), None) if model is not None else None
    if source is not None and source._r.rPr is not None:
        run._r.insert(0, copy.deepcopy(source._r.rPr))
    return new


def _set_row(row: Any, line: str) -> bool:
    cells = row.cells
    values = [v.strip() for v in line.split(CELL_SEP.strip())]
    if len(values) != len(cells):
        return False
    done = set()
    for cell, value in zip(cells, values):
        if id(cell._tc) in done:  # celle unite: ripetute nella riga
            continue
        done.add(id(cell._tc))
        if cell.text.strip() == value:
            continue
        lines = [p for p in cell.paragraphs if p.text.strip()] or cell.paragraphs[:1]
        set_paragraph_text(lines[0], value)
        for extra in lines[1:]:
            set_paragraph_text(extra, "")
    return True


def apply_text(doc: Any, new_text: str) -> List[str]:
    """Porta ``doc`` al testo ``new_text``. Restituisce le righe che non e' stato possibile inserire."""
    slots: List[Tuple[str, Any]] = [("p", p) for p in doc.paragraphs]
    slots += [("row", row) for table in doc.tables for row in table.rows]
    old_lines: List[Tuple[str, int, int]] = []  # (riga, slot, numero di riga nello slot)
    content: Dict[int, List[str]] = {}
    for i, (kind, obj) in enumerate(slots):
        text = obj.text if kind == "p" else CELL_SEP.join(c.text.strip() for c in obj.cells)
        content[i] = text.split("\n")
        old_lines += [(ln.strip(), i, k) for k, ln in enumerate(content[i]) if ln.strip()]
    new_lines = [ln.strip() for ln in new_text.splitlines() if ln.strip()]
    missed: List[str] = []
    inserts: List[Tuple[int, List[str]]] = []
    changed: Dict[int, List[Any]] = {}
    matcher = difflib.SequenceMatcher(None, [o[0] for o in old_lines], new_lines, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        for k in range(i1, i2):
            _t, slot, n = old_lines[k]
            row = changed.setdefault(slot, list(content[slot]))
            row[n] = new_lines[j1 + k - i1] if j1 + k - i1 < j2 else None
        extra = new_lines[j1 + (i2 - i1):j2]
        if extra:
            anchor = old_lines[i2 - 1][1] if i2 else -1
            inserts.append((anchor, extra))
    for anchor, extra in reversed(inserts):
        kind, obj = slots[anchor] if anchor >= 0 else ("", None)
        if kind == "row":  # dopo la tabella
            element, model = obj._tr.getparent(), None
            style = next((p for p in reversed(doc.paragraphs) if p.text.strip()), None)
            model = style
        elif obj is not None:
            element, model = obj._p, obj
        else:
            first = next((p for p in doc.paragraphs), None)
            if first is None:
                missed += extra
                continue
            model = next((p for p in doc.paragraphs if p.text.strip()), first)
            for line in extra:
                node = _insert_after(first._p, model, line)
                first._p.addprevious(node)
            continue
        for line in extra:
            element = _insert_after(element, model, line)
    for slot, lines in changed.items():
        kind, obj = slots[slot]
        kept = [ln for ln in lines if ln is not None]
        if kind == "p":
            only_text = all(_run_has_text_only(r) for r in obj.runs)
            if not any(ln.strip() for ln in kept) and only_text and obj._p.getnext() is not None:
                obj._p.getparent().remove(obj._p)
            else:
                set_paragraph_text(obj, "\n".join(kept))
        elif not kept:
            table = obj._tr.getparent()
            table.remove(obj._tr)
            if not table.tr_lst:  # una tabella senza righe rende il file illeggibile in Word
                table.getparent().remove(table)
        elif not _set_row(obj, " ".join(kept)):
            missed += kept
    return missed


__all__ = ["apply_text", "set_paragraph_text"]
