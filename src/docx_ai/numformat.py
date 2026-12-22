"""Numeri, date e valori come li scrive e li legge l'utente.

In italiano 1.234,50 (punto per le migliaia, virgola per i decimali), in inglese 1,234.50.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

_THOUSANDS = {",": re.compile(r"-?\d{1,3}(?:\.\d{3})+"), ".": re.compile(r"-?\d{1,3}(?:,\d{3})+")}


def parse_number(text: Any, *, decimal: str = ",") -> Optional[float]:
    """"1.234,50 €" -> 1234.5; None se non e' un numero solo. ``decimal`` risolve i casi
    ambigui: "1.234" vale 1234 con la virgola decimale, 1.234 con il punto."""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    s = re.sub(r"[\s\u00a0\u202f'€$£]|\b(?:eur|euro|usd)\b", "", str(text), flags=re.I)
    if not re.fullmatch(r"[+-]?[\d.,]*\d[.,]?", s):
        return None
    if "," in s and "." in s:  # l'ultimo separatore e' quello decimale
        dec = max(",", ".", key=s.rfind)
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif _THOUSANDS[decimal].fullmatch(s) or s.count(",") > 1 or s.count(".") > 1:
        s = s.replace(",", "").replace(".", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def format_number(value: Any, *, decimal: str = ",") -> str:
    """1234.5 -> "1234,5" (senza migliaia: resta riscrivibile a mano)."""
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value).replace(".", decimal)
    return str(value)


def format_when(iso: Any, *, time_too: bool = True) -> str:
    """"2026-10-05T14:30:00" -> "05/10/2026 14:30"; il testo com'e' se non e' una data."""
    text = str(iso or "")
    try:
        d = datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        return text
    return d.strftime("%d/%m/%Y %H:%M" if time_too and len(text) > 10 else "%d/%m/%Y")


def parse_day(text: Any) -> Optional[str]:
    """"5/10/2026" -> "2026-10-05"; None se non e' solo una data; ValueError se il giorno non esiste."""
    m = re.fullmatch(r"\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\s*", str(text or ""))
    if not m:
        return None
    day, month, year = map(int, m.groups())
    return datetime(year, month, day).strftime("%Y-%m-%d")


_ISO_DAY = re.compile(r"\s*\d{4}-\d{2}-\d{2}\s*")


def shown_day(value: Any) -> str:
    """Data dell'AI (2026-10-05) come la scrive l'utente e come esce nel documento: 05/10/2026."""
    text = str(value)
    return format_when(text.strip()) if _ISO_DAY.fullmatch(text) else text


def stored_day(text: str) -> str:
    """Contrario di ``shown_day``; un giorno che non esiste (31/02/2026) resta com'e'."""
    try:
        return parse_day(text) or text
    except ValueError:
        return text


def enum_label(value: Any) -> str:
    """Voce di un elenco come la legge l'utente: "manutenzione_straordinaria" -> "manutenzione straordinaria"."""
    return "" if value is None else str(value).replace("_", " ")
