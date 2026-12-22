"""PDF exporter using ReportLab.

Renders the structured JSON data into a standard DOCX.AI report layout.
This is NOT a pixel-perfect rendering of an arbitrary DOCX/XLSX; that would
require a real Office rendering engine. It is a deterministic, branded PDF
representation of the approved structured data.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    PageBreak,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..numformat import format_number
from ..ui.i18n import current_language, set_language, t

LOG = logging.getLogger(__name__)

# caratteri di sistema con tutte le lettere accentate europee: con quelli standard del PDF
# "Łukasz" usciva con un quadratino nero
_FONTS = (("arial.ttf", "arialbd.ttf"), ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"))


def _fonts() -> Tuple[str, str]:
    """(normale, grassetto): caratteri di sistema se ci sono, altrimenti quelli standard."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "DocxAI" in pdfmetrics.getRegisteredFontNames():
        return "DocxAI", "DocxAI-Bold"
    for regular, bold in _FONTS:
        try:
            pdfmetrics.registerFont(TTFont("DocxAI-Bold", bold))
            pdfmetrics.registerFont(TTFont("DocxAI", regular))
            pdfmetrics.registerFontFamily("DocxAI", normal="DocxAI", bold="DocxAI-Bold",
                                          italic="DocxAI", boldItalic="DocxAI-Bold")
            return "DocxAI", "DocxAI-Bold"
        except Exception:  # noqa: BLE001 - carattere assente su questo PC
            continue
    return "Helvetica", "Helvetica-Bold"


def _labelize(key: str, spec: Any = None) -> str:
    title = spec.get("title") if isinstance(spec, dict) else None
    return str(title) if title else key.replace("_", " ").strip().capitalize()


def _rich(text: Any) -> str:
    """Testo dell'utente per Paragraph: "<", ">" e "&" restano caratteri (non tag)."""
    return escape(str(text)).replace("\n", "<br/>")


def _format_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, list):
        if not value:
            return "—"
        parts: List[str] = []
        for idx, item in enumerate(value, 1):
            if isinstance(item, dict):
                inner = "  ".join(f"{k}: {format_number(v)}" for k, v in item.items())
                parts.append(f"{idx}. {inner}")
            else:
                parts.append(f"{idx}. {format_number(item)}")
        return "\n".join(parts)
    if isinstance(value, dict):
        return "  ".join(f"{k}: {format_number(v)}" for k, v in value.items())
    return format_number(value)


def _group_fields(schema_props: Dict[str, Any], data: Dict[str, Any]
                  ) -> Tuple[List[Tuple[str, Any]], List[Tuple[str, Any]]]:
    """Return (scalar_fields, list_fields).

    List fields (arrays of objects or strings) are rendered as separate tables.
    """
    scalars: List[Tuple[str, Any]] = []
    lists: List[Tuple[str, Any]] = []
    for key in schema_props.keys() if schema_props else data.keys():
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, list):
            lists.append((key, value))
        else:
            scalars.append((key, value))
    return scalars, lists


def _style_table_base() -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0d3b66")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), _fonts()[1]),
        ("FONTSIZE", (0, 0), (-1, 0), 10),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.whitesmoke, colors.HexColor("#fafafa")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])


def _build_list_table(title: str, value: Any, spec: Any = None) -> List[Any]:
    regular, bold = _fonts()
    story: List[Any] = [Paragraph(
        _rich(_labelize(title, spec)),
        ParagraphStyle(name="ListTitle", fontName=bold, fontSize=11, textColor=colors.HexColor("#0d3b66"),
                       spaceBefore=10, spaceAfter=4),
    )]
    if not value:
        story.append(Paragraph(t("Nessun elemento."),
                               ParagraphStyle(name="Empty", fontName=regular, fontSize=9, textColor=colors.gray)))
        return story
    # le celle vanno a capo: con il testo semplice le tabelle larghe uscivano dalla pagina
    cell = ParagraphStyle("Cell", fontName=regular, fontSize=9.5, leading=12)
    head = ParagraphStyle("CellHead", fontName=bold, fontSize=10, leading=12, textColor=colors.white)
    if isinstance(value[0], dict):
        items = (spec or {}).get("items") if isinstance(spec, dict) else None
        props = (items or {}).get("properties") or {}
        keys = list(dict.fromkeys(k for row in value if isinstance(row, dict) for k in row))
        header = [Paragraph(_rich(_labelize(k, props.get(k))), head) for k in keys]
        body = [[Paragraph(_rich(_format_value(row.get(k, "") if isinstance(row, dict) else "")), cell)
                 for k in keys] for row in value]
        widths: Tuple[float, ...] = (17 * cm / max(1, len(keys)),) * len(keys)
        chunk = 80
    else:
        header = ["#", t("Elemento")]
        body = [[str(i), Paragraph(_rich(_format_value(row)), cell)] for i, row in enumerate(value, 1)]
        widths, chunk = (1 * cm, 16 * cm), 200
    # elenchi enormi divisi in piu' tabelle, cosi' l'impaginazione resta veloce
    for start in range(0, len(body), chunk):
        if start:
            story.append(PageBreak())
        tbl = Table([header, *body[start:start + chunk]], repeatRows=1, splitInRow=1, colWidths=widths)
        tbl.setStyle(_style_table_base())
        story.append(tbl)
    return story


def _insert_pagebreak_every(story: List[Any], every: int = 500) -> List[Any]:
    """Insert PageBreak() sentinel every N non-break flowables.

    ReportLab SimpleDocTemplate already splits oversized content across pages,
    but for extremely long stories (thousands of list rows / paragraphs) the
    layout engine can exceed reasonable time/memory without intermediate
    breaks. Inserting explicit PageBreak() sentinels keeps each page chunk
    small.
    """
    out: List[Any] = []
    count = 0
    for item in story:
        if isinstance(item, PageBreak):
            count = 0
            out.append(item)
            continue
        out.append(item)
        count += 1
        if count >= every:
            out.append(PageBreak())
            count = 0
    return out


def export_pdf(
    output_path: Path,
    data: Dict[str, Any],
    schema: Dict[str, Any] | None = None,
    *,
    report_id: str = "",
    module_name: str = "",
    review_notes: str = "",
    photos: List[Tuple[Path, str]] | None = None,
    lang: str = "",
) -> Path:
    """Esporta il rapporto in PDF. ``photos`` = [(percorso immagine, didascalia)]; ``lang`` serve
    quando gira in un processo separato, che riparte sempre dall'italiano."""
    if lang and lang != current_language():
        set_language(lang)
    regular, bold = _fonts()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    schema_props = schema.get("properties", {}) if schema else {}
    scalars, lists = _group_fields(schema_props, data)

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title=module_name or t("Documento"),
        author="DOCX.AI",
        subject=report_id or "",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontName=bold,
                        fontSize=18, textColor=colors.HexColor("#0d3b66"), spaceAfter=4)
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], fontName=regular, fontSize=9,
                                textColor=colors.gray, alignment=TA_CENTER,
                                spaceAfter=10)
    label_style = ParagraphStyle("Label", fontName=bold,
                                 fontSize=10, textColor=colors.HexColor("#1f2937"))
    value_style = ParagraphStyle("Value", fontName=regular,
                                 fontSize=10, textColor=colors.black, leading=13)

    story: List[Any] = []

    # Header
    story.append(Paragraph(
        _rich(module_name or t("Documento")),
        h1,
    ))
    pieces = []
    if report_id:
        pieces.append(f"ID: {escape(report_id)}")
    pieces.append(t("Generato: {ts}", ts=time.strftime(
        "%m/%d/%Y %H:%M" if current_language() == "en-US" else "%d/%m/%Y %H:%M")))
    pieces.append("DOCX.AI")
    story.append(Paragraph(" &nbsp;|&nbsp; ".join(pieces), meta_style))
    story.append(Spacer(1, 0.3 * cm))

    # Scalar table (split every 60 data rows so long reports don't produce
    # a single 2000-row Table outside page bounds)
    header_row = [t("Campo"), t("Valore")]
    scalar_chunk: List[List[Any]] = [header_row]
    for idx, (key, value) in enumerate(scalars, 1):
        scalar_chunk.append([
            Paragraph(_rich(_labelize(key, schema_props.get(key))), label_style),
            Paragraph(_rich(_format_value(value)), value_style),
        ])
        if idx % 60 == 0:
            tbl = Table(scalar_chunk, repeatRows=1, splitInRow=1, colWidths=(5.5 * cm, 11.5 * cm))
            tbl.setStyle(_style_table_base())
            story.append(tbl)
            story.append(PageBreak())
            scalar_chunk = [header_row]
    if len(scalar_chunk) > 1:
        tbl = Table(scalar_chunk, repeatRows=1, splitInRow=1, colWidths=(5.5 * cm, 11.5 * cm))
        tbl.setStyle(_style_table_base())
        story.append(tbl)

    # List tables
    for title, value in lists:
        story.extend(_build_list_table(title, value, schema_props.get(title)))

    # Review notes section (printed before the DOCX.AI footer)
    if review_notes:
        story.append(Spacer(1, 0.5 * cm))
        story.append(HRFlowable(width="100%", thickness=0.3, color=colors.HexColor("#cbd5e1"),
                                spaceBefore=6, spaceAfter=8))
        story.append(Paragraph(
            t("Note del revisore"),
            ParagraphStyle("NotesTitle", parent=styles["Normal"],
                           fontSize=10, fontName=bold,
                           textColor=colors.HexColor("#0f172a"),
                           spaceAfter=4, spaceBefore=4),
        ))
        for para in [p.strip() for p in str(review_notes).splitlines() if p.strip()]:
            story.append(Paragraph(
                _rich(para),
                ParagraphStyle("NotesBody", parent=styles["Normal"], fontName=regular,
                               fontSize=9, leading=12,
                               textColor=colors.HexColor("#334155"),
                               spaceAfter=3),
            ))

    if photos:
        story.extend(_build_photo_section(photos, styles))

    # Footer note
    story.append(Spacer(1, 0.6 * cm))
    story.append(Paragraph(
        t("Documento generato da DOCX.AI su dati approvati. "
          "Il file JSON approvato è fonte ufficiale dei campi."),
        ParagraphStyle("Footer", fontName=regular, fontSize=8, textColor=colors.gray,
                       alignment=TA_CENTER, spaceBefore=12),
    ))

    # Final guardrail: ensure very long stories get explicit page breaks
    # every 500 flowables so layout stays bounded.
    story = _insert_pagebreak_every(story, every=500)

    LOG.info("PDF export: building report with %s story flowables, module=%s",
             len(story), module_name or "-")
    doc.build(story)
    return output_path


def _build_photo_section(photos: List[Tuple[Path, str]], styles: Any) -> List[Any]:
    """Foto allegate: due per riga, ridimensionate e con didascalia."""
    from reportlab.platypus import Image as RLImage

    regular, bold = _fonts()
    out: List[Any] = [PageBreak(), Paragraph(
        t("Documentazione fotografica"),
        ParagraphStyle("PhotoTitle", parent=styles["Heading2"], fontName=bold, fontSize=13,
                       textColor=colors.HexColor("#0d3b66"), spaceAfter=8))]
    cap_style = ParagraphStyle("Caption", fontName=regular, fontSize=8, leading=10, alignment=TA_CENTER,
                               textColor=colors.HexColor("#334155"))
    max_w, max_h = 8.2 * cm, 7.0 * cm
    cells: List[Any] = []
    for idx, (path, caption) in enumerate(photos, 1):
        try:
            from PIL import Image as PILImage
            with PILImage.open(path) as im:
                w, h = im.size
            scale = min(max_w / w, max_h / h)
            img = RLImage(str(path), width=w * scale, height=h * scale)
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Foto non inseribile nel PDF (%s): %s", path, exc)
            continue
        cells.append([img, Paragraph(_rich(t("Foto {n}", n=idx) + (f" - {caption}" if caption else "")), cap_style)])
    rows = []
    for i in range(0, len(cells), 2):
        pair = cells[i:i + 2]
        rows.append([c[0] for c in pair] + [""] * (2 - len(pair)))
        rows.append([c[1] for c in pair] + [""] * (2 - len(pair)))
    if rows:
        tbl = Table(rows, colWidths=(8.5 * cm, 8.5 * cm))
        tbl.setStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                      ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])
        out.append(tbl)
    return out
