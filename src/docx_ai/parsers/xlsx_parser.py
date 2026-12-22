"""XLSX parser / text extractor / cell writer.

Uses openpyxl (read_only=False so we can also write). Enforces defusedxml if
available, and never evaluates formulas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

try:
    from defusedxml.common import DTDForbidden, EntitiesForbidden
except Exception:  # pragma: no cover
    DTDForbidden = Exception  # type: ignore[assignment,misc]
    EntitiesForbidden = Exception  # type: ignore[assignment,misc]

from openpyxl import load_workbook
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet


@dataclass
class XlsxExtraction:
    full_text: str
    sheets: Dict[str, List[List[Any]]] = field(default_factory=dict)
    placeholders: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)


def load_workbook_safe(path: Path, *, formulas: bool = False) -> Workbook:
    """``formulas=True`` conserva le formule: serve per riscrivere il file (altrimenti i totali
    del modello diventavano numeri fissi, calcolati prima della compilazione)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"XLSX non trovato: {path}")
    # data_only = True -> le formule restituiscono l'ultimo valore calcolato,
    # non vengono valutate da openpyxl e non vengono eseguite.
    return load_workbook(str(path), data_only=not formulas, keep_vba=False, read_only=False)


def extract_text(wb: Workbook) -> XlsxExtraction:
    out = XlsxExtraction(full_text="")
    from .docx_parser import _PLACEHOLDER_RE as ph_re
    placeholders: Dict[str, None] = {}  # ordine di apparizione
    pieces: List[str] = []
    for ws in wb.worksheets:
        title = ws.title or ""
        pieces.append(f"[Sheet: {title}]")
        rows: List[List[Any]] = []
        for row in ws.iter_rows(values_only=True):
            row_values: List[Any] = list(row)
            rows.append(row_values)
            cell_strs = []
            for value in row_values:
                s = "" if value is None else str(value)
                cell_strs.append(s)
                for ph in ph_re.findall(s):
                    placeholders.setdefault(ph, None)
            pieces.append(" | ".join(cell_strs))
        out.sheets[title] = rows
    out.full_text = "\n".join(pieces)
    out.placeholders = list(placeholders)
    out.meta["sheet_count"] = len(wb.worksheets)
    return out


def _cell_value_for_write(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, list):
        return "\n".join(_line_for(v) for v in value)
    if isinstance(value, dict):
        return "\n".join(f"{k}: {_line_for(v)}" for k, v in value.items())
    return value


def _write(cell: Any, value: Any) -> None:
    cell.value = value
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"  # un testo che comincia con "=" non e' una formula


def _line_for(value: Any) -> str:
    if isinstance(value, dict):
        from .docx_parser import display_row
        return display_row(value)
    return "" if value is None else str(value)


def apply_mapping(
    wb: Workbook,
    mapping: Dict[str, Any],
    values: Dict[str, Any],
) -> List[str]:
    """Apply a mapping file of the form::

        {"field": {"type": "cell", "sheet": "Rapporto", "cell": "B4"},
         "field2": {"type": "joined_cell", "sheet": "Rapporto", "cell": "B11", "separator": "\\n"}}

    Returns a list of applied field names.
    """
    from .docx_parser import _PLACEHOLDER_RE as ph_re
    applied: List[str] = []
    written = set()
    in_place = set()  # campi rimasti dove il modello ha il loro {{segnaposto}}
    sheets: Dict[str, Worksheet] = {ws.title: ws for ws in wb.worksheets}
    for fld, spec in mapping.items():
        if fld not in values or not isinstance(spec, dict):
            continue
        sheet_name = spec.get("sheet")
        cell_ref = spec.get("cell") or ""
        if not cell_ref:
            continue
        # FR51: multi-sheet SheetName!Cell bang-split backward compat
        if "!" in cell_ref and not sheet_name:
            split = cell_ref.split("!", 1)
            sheet_name = split[0].strip()
            cell_ref = split[1].strip()
        sheet = sheets.get(sheet_name) if sheet_name else wb.active
        if sheet is None:
            continue
        typ = spec.get("type", "cell")
        if not cell_ref:
            continue
        value = values[fld]
        old = sheet[cell_ref].value
        if isinstance(old, str) and fld in ph_re.findall(old):
            in_place.add(fld)
            if not ph_re.fullmatch(old.strip()):  # "Ditta: {{ditta}}": il testo attorno resta
                applied.append(fld)
                continue
        if typ == "joined_cell":
            sep = spec.get("separator", "\n")
            if isinstance(value, list):
                text = sep.join(_line_for(v) for v in value)
            else:
                text = _line_for(value)
            _write(sheet[cell_ref], text)
        else:
            _write(sheet[cell_ref], _cell_value_for_write(value))
        applied.append(fld)
        written.add((sheet.title, sheet[cell_ref].coordinate))
    # segnaposto rimasti: campi ripetuti o dentro una frase si compilano, quelli tolti o
    # spostati altrove diventano vuoti (prima il documento usciva con "{{campo}}" scritto)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                old = cell.value
                if not isinstance(old, str) or "{{" not in old or (ws.title, cell.coordinate) in written:
                    continue
                m = ph_re.fullmatch(old.strip())
                if m:
                    _write(cell, _cell_value_for_write(values[m[1]]) if m[1] in in_place else None)
                elif ph_re.search(old):
                    _write(cell, ph_re.sub(lambda g: _line_for(_cell_value_for_write(values[g[1]]))
                                           if g[1] in in_place else "", old))
    return applied
