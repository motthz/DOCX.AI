"""Regressioni trovate negli audit da utente successivi alla 0.11.0: ogni test riproduce un
difetto visto usando l'app (PDF, importazione, storico, modelli, finestre)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from docx_ai.numformat import enum_label, format_number, format_when, parse_day, parse_number  # noqa: E402
from tests.test_features import AppTestCase  # noqa: E402


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="docx_audit_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class MemoryCleanupTests(unittest.TestCase):
    def test_garbage_collection_runs_only_from_the_window_thread(self):
        import gc

        from docx_ai.ui.shell import collect_on_main_thread

        class FakeRoot:
            def __init__(self):
                self.jobs = []

            def after(self, _ms, job):
                self.jobs.append(job)

        self.addCleanup(gc.enable)
        root = FakeRoot()
        collect_on_main_thread(root)
        self.assertFalse(gc.isenabled())
        keep = [[] for _ in range(gc.get_threshold()[0] * 3)]
        before = gc.get_count()[0]
        root.jobs.pop()()
        self.assertLess(gc.get_count()[0], before)
        self.assertEqual(len(root.jobs), 1)
        del keep


class ExcelTemplateTests(TmpCase):
    def test_every_placeholder_is_filled_or_blank_and_formulas_survive(self):
        from openpyxl import Workbook, load_workbook

        from docx_ai.exporters.xlsx_exporter import export_xlsx

        wb = Workbook()
        ws = wb.active
        ws.title = "F"
        cells = {"A1": "Ditta: {{ditta}} del {{data}}", "B2": "{{cliente}}", "B9": "{{cliente}}",
                 "B3": "{{tolto}}", "B4": "{{spostato}}", "B5": "{{importo}}", "B6": "=B5*2", "B7": "{{nota}}"}
        for ref, text in cells.items():
            ws[ref] = text
        wb.save(self.tmp / "t.xlsx")
        where = {"ditta": "A1", "data": "A1", "cliente": "B2", "spostato": "C4", "importo": "B5", "nota": "B7"}
        mapping = {k: {"type": "cell", "sheet": "F", "cell": c} for k, c in where.items()}
        export_xlsx(self.tmp / "t.xlsx", self.tmp / "o.xlsx", mapping,
                    {"ditta": "Alfa", "data": "05/10/2026", "cliente": "Rossi", "tolto": "X",
                     "spostato": "Y", "importo": 12.5, "nota": "=1+1"})
        out = load_workbook(self.tmp / "o.xlsx")["F"]
        got = {ref: out[ref].value for ref in (*cells, "C4")}
        self.assertEqual(got, {"A1": "Ditta: Alfa del 05/10/2026", "B2": "Rossi", "B9": "Rossi", "B3": None,
                               "B4": None, "C4": "Y", "B5": 12.5, "B6": "=B5*2", "B7": "=1+1"})
        self.assertEqual(out["B7"].data_type, "s")


class EnglishTests(TmpCase):
    def test_audit_report_and_errors_follow_language(self):
        from docx_ai.docintelligence.audit_checks import run_checks
        from docx_ai.docintelligence.document_loader import LoadedDocument
        from docx_ai.security import SecurityError, SecurityLimits, validate_extension
        from docx_ai.ui.i18n import set_language
        self.addCleanup(set_language, "it-IT")
        doc = LoadedDocument(path=self.tmp / "pratica.txt", ext=".txt", file_sha256="x", size_bytes=1,
                             full_text="Data apertura: 10/10/2026\nData chiusura: 01/10/2026\nFirma: ____\n")
        for lang, title, err in (("it-IT", "pratica.txt: chiusura precedente all'apertura", "Tipo di file non consentito"),
                                 ("en-US", "pratica.txt: closed before it was opened", "File type not allowed")):
            set_language(lang)
            self.assertIn(title, [i.title for i in run_checks([doc])])
            with self.assertRaises(SecurityError) as cm:
                validate_extension(Path("x.exe"), SecurityLimits())
            self.assertIn(err, str(cm.exception))


class NumberTests(unittest.TestCase):
    def test_italian_and_english_numbers(self):
        for text, want in (("1.234,50 €", 1234.5), ("1,234.50", 1234.5), ("1.234", 1234.0), ("12,5", 12.5),
                           ("€ 680", 680.0), ("-3", -3.0), ("circa 5", None), ("12-13", None), ("", None)):
            self.assertEqual(parse_number(text), want, text)
        self.assertEqual(parse_number("1.234", decimal="."), 1.234)

    def test_display(self):
        self.assertEqual(format_number(1234.5), "1234,5")
        self.assertEqual(format_number(680.0), "680")
        self.assertEqual(format_when("2026-10-05T14:30:00"), "05/10/2026 14:30")
        self.assertEqual(format_when("non una data"), "non una data")
        self.assertEqual(enum_label("manutenzione_straordinaria"), "manutenzione straordinaria")

    def test_typed_dates(self):
        self.assertEqual(parse_day("5/10/2026"), "2026-10-05")
        self.assertIsNone(parse_day("entro il 5/10/2026"))
        with self.assertRaises(ValueError):
            parse_day("31/02/2026")


class SummaryTests(TmpCase):
    def test_excel_summary_is_readable_in_the_app_language(self):
        from openpyxl import load_workbook
        from docx_ai.exporters.summary_xlsx import export_summary
        from docx_ai.ui import i18n
        row = {"id": 1, "module": "M", "status": "exported", "created_at": "2026-10-05T14:30:00",
               "final_json": json.dumps({"scadenza": "2026-11-20", "vuoto": "NON_SPECIFICATO"})}
        before = i18n.current_language()
        self.addCleanup(i18n.set_language, before)
        for lang, sheet, state in (("it-IT", "Documenti", "Esportato"), ("en-US", "Documents", "Exported")):
            i18n.set_language(lang)
            ws = load_workbook(export_summary([row], self.tmp / f"{lang}.xlsx"))[sheet]
            values = [c.value for c in ws[2]]
            self.assertEqual(values[2:4], [state, "05/10/2026 14:30"])
            self.assertEqual(values[6:], ["20/11/2026", None])


class ImportTableTests(TmpCase):
    def test_quoted_newlines_and_repeated_headers(self):
        from docx_ai.services.import_service import _convert, read_table
        p = self.tmp / "t.csv"
        text = 'Cliente;Note;Note;Importo\nACME;"prima riga\nseconda riga";altro;"1.234,50"\n'
        for eol in ("\n", "\r\n"):  # i CSV creati su Windows hanno \r\n anche dentro le celle
            with self.subTest(eol=eol):
                p.write_bytes(text.replace("\n", eol).encode("utf-8"))
                table = read_table(p)
                self.assertEqual(table.headers, ["Cliente", "Note", "Note (2)", "Importo"])
                self.assertEqual(len(table.rows), 1)
                self.assertEqual(table.rows[0][1], "prima riga\nseconda riga")
                self.assertEqual(_convert(table.rows[0][3], {"type": "number"}), 1234.5)


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader
    return "\n".join(page.extract_text() for page in PdfReader(str(path)).pages)


class PdfTests(TmpCase):
    def test_review_notes_and_markup_like_text(self):
        # una nota del revisore, o un "<" nel testo, faceva fallire l'esportazione
        from docx_ai.exporters.pdf_exporter import export_pdf
        out = export_pdf(self.tmp / "a.pdf", {"esito_prova": "usa <b>grassetto & temp < 50"},
                         {"properties": {"esito_prova": {}}}, module_name="A & <B>", review_notes="nota <1> & 2")
        text = _pdf_text(out)
        for piece in ("usa <b>grassetto & temp < 50", "nota <1> & 2", "Esito prova", "A & <B>"):
            self.assertIn(piece, text)

    def test_wide_tables_and_very_long_cells_fit_the_page(self):
        from docx_ai.exporters.pdf_exporter import export_pdf
        rows = [{"attivita": "Sostituire la cinghia del compressore e verificare " * 4, "responsabile": "Rossi"},
                {"attivita": "breve", "scadenza": "05/10/2026"}]
        out = export_pdf(self.tmp / "b.pdf", {"azioni": rows, "note": "parola lunga " * 2500},
                         {"properties": {"azioni": {"title": "Azioni decise"}, "note": {}}})
        text = _pdf_text(out)
        self.assertIn("Azioni decise", text)
        self.assertIn("05/10/2026", text)  # colonna presente solo nella seconda riga


class DocxRevisionTests(TmpCase):
    def test_edit_keeps_formatting_and_tables(self):
        from docx import Document
        from docx_ai.docintelligence.docx_revision import apply_text
        doc = Document()
        p = doc.add_paragraph()
        p.add_run("Responsabile: ").bold = True
        p.add_run("Rossi")
        doc.add_paragraph("Riga che resta uguale")
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Olio", "5W"
        text = "\n".join([*(x.text for x in doc.paragraphs), " | ".join(c.text for c in table.rows[0].cells)])
        left = apply_text(doc, text.replace("Rossi", "Bianchi").replace("5W", "10W"))
        self.assertEqual(left, [])
        self.assertEqual(doc.paragraphs[0].text, "Responsabile: Bianchi")
        self.assertTrue(doc.paragraphs[0].runs[0].bold)
        self.assertEqual(doc.paragraphs[1].text, "Riga che resta uguale")
        self.assertEqual(doc.tables[0].cell(0, 1).text, "10W")

    def test_long_text_is_split_without_losing_the_tail(self):
        from docx_ai.docintelligence.document_modifier import _split_long
        text = "\n".join(f"riga {i}" for i in range(500))
        head, tail = _split_long(text, 1000)
        self.assertEqual(head + tail, text)
        self.assertTrue(len(head) <= 1000 and tail.startswith("\n"))
        self.assertEqual(_split_long("breve", 1000), ("breve", ""))


class ModuleTests(AppTestCase):
    def test_duplicate_is_named_and_starts_clean(self):
        mm = self.app.module_manager
        mm.bump_version(self.mod.slug, new_schema={**self.mod.schema, "title": "Nuovo titolo"})
        copy = mm.duplicate_module(self.mod.slug)
        self.assertIn("(copia)", copy.name)
        folder = mm.workspace / copy.slug
        self.assertFalse((folder / "_versions").exists() and any((folder / "_versions").iterdir()))

    def test_old_versions_pruned_by_number(self):
        root = self.tmp / "versioni"
        for i in range(1, 13):
            (root / f"v1.0.{i}").mkdir(parents=True)
        self.app.module_manager._prune_version_snapshots(root, keep=3)
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["v1.0.10", "v1.0.11", "v1.0.12"])

    def test_exported_documents_count_as_approved(self):
        rid = self._report()
        self.app.reports.approve_draft(rid, {"apparecchiatura": "C-12", "note": "ok"})
        self.app.db.update_report(rid, status="exported")
        self.assertIn(rid, [r["id"] for r in self.app.db.list_approved_reports(self.mod.id)])


class GuideTests(unittest.TestCase):
    def test_soft_wrapped_lines_become_one_block(self):
        from docx_ai.ui.dialogs.guide import _blocks
        md = ["Testo su", "due righe.", "", "- voce *uno*", "  che continua", "- voce due", "> nota", "| A | B |"]
        self.assertEqual(list(_blocks(md)), [("p", "Testo su due righe."), ("li", "•  voce *uno* che continua"),
                                             ("li", "•  voce due"), ("quote", "nota"), ("row", "| A | B |")])


class WindowTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import customtkinter as ctk
        try:
            self.root = ctk.CTk()
        except tk.TclError:
            self.skipTest("Tk non disponibile")
        self.addCleanup(self.root.destroy)

    def _pump(self, seconds: float) -> None:
        import time
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def test_mapping_editor_round_trip(self):
        from docx_ai.ui.mapping_editor_dialog import MappingEditorDialog
        folder = ROOT / "examples" / "modules" / "Richiesta_acquisto"
        mapping = json.loads((folder / "mapping.json").read_text(encoding="utf-8"))
        mapping["righe"] = {"type": "joined_cell", "sheet": "Richiesta", "cell": "B20", "separator": "\n"}
        dlg = MappingEditorDialog(self.root, next(folder.rglob("*.xlsx")), mapping, {})
        out = dlg._collect_mapping()
        dlg.top.destroy()
        self.assertEqual(out["righe"], mapping["righe"])
        self.assertEqual({k: v["cell"] for k, v in out.items()}, {k: v["cell"] for k, v in mapping.items()})

    def test_shortened_label_never_loops(self):
        """L'etichetta con "…" oscillava tra due larghezze e l'app restava bloccata."""
        import customtkinter as ctk
        from docx_ai.ui.widgets import elide
        self.root.geometry("400x200")
        for width in range(180, 200):
            row = ctk.CTkFrame(self.root)
            row.pack(fill="x")
            box = ctk.CTkFrame(row, width=width)
            box.pack(side="left", fill="x", expand=True)
            elide(ctk.CTkLabel(box, text="", width=10), "testo lungo da accorciare " * 6).pack(fill="x")
        guard = threading.Timer(20, lambda: sys.exit("etichetta in ciclo"))
        guard.daemon = True
        guard.start()
        self._pump(0.4)
        guard.cancel()

    def test_text_size_reaches_plain_tk_text(self):
        """Al 130% le fonti della revisione, la guida e i suggerimenti restavano al 100%."""
        import customtkinter as ctk
        from docx_ai.ui import design
        self.addCleanup(ctk.set_widget_scaling, design.user_scale())
        ctk.set_widget_scaling(1.3)
        self.assertEqual(design.tk_font("Segoe UI", 10, "bold"), ("Segoe UI", 13, "bold"))
        self.assertEqual(design.canvas_font("body")[1], -round(design.TYPE_SCALE["body"][1] * 1.3))
        for path in (ROOT / "src" / "docx_ai" / "ui" / "dialogs").glob("*.py"):
            fixed = [r for r in path.read_text(encoding="utf-8").splitlines()
                     if 'font=("' in r and "create_text" not in r]  # sul foglio Excel le righe sono fisse
            self.assertEqual(fixed, [], path.name)

    def test_orphan_timer_never_runs_another_command(self):
        """Il timer di un pannello distrutto eseguiva la voce di un menu appena creato."""
        import tkinter as tk
        from docx_ai.ui import design  # noqa: F401 - rende unici i nomi dei comandi
        names, hits = set(), []
        for _ in range(300):
            old = tk.Frame(self.root)
            old.after(1, lambda: None)
            names.update(old._tclCommands)
            old.destroy()
            panel = tk.Frame(self.root)
            menu = tk.Menu(panel)
            for voice in ("Testo", "Numero", "Elenco"):
                menu.add_command(label=voice, command=lambda v=voice: hits.append(v))
            names.update(menu._tclCommands)
            self.root.after(2)
            self.root.update()
            panel.destroy()
        self.assertEqual(hits, [])
        self.assertEqual(len(names), 300 * 4)

    def test_long_module_name_is_shortened(self):
        import customtkinter as ctk
        from docx_ai.ui.widgets import Chip
        self.root.geometry("300x100")
        row = ctk.CTkFrame(self.root)
        row.pack(fill="x")
        head = ctk.CTkLabel(row, text="Nuovo documento")
        head.pack(side="left")
        chip = Chip(row, "—", "info").shrink_in(row, head)
        chip.pack(side="left", padx=10)
        self._pump(0.2)
        chip.set("Rapporto di manutenzione ordinaria e straordinaria", "info")
        self._pump(0.2)
        self.assertTrue(chip.cget("text").strip().startswith("Rapp"))
        self.assertTrue(chip.cget("text").strip().endswith("…"))
        self.assertLessEqual(chip._label.winfo_reqwidth(), chip._label.winfo_width())
        chip.set("Verbale", "info")
        self.assertEqual(chip.cget("text"), " Verbale ")

    def test_scrolled_list_shows_shorter_content(self):
        """Elenco scorso in basso e ricerca senza risultati: il messaggio restava fuori vista."""
        import customtkinter as ctk
        from docx_ai.ui.widgets import FitScroll, clear
        self.root.geometry("300x200")
        box = FitScroll(self.root, stretch=False)
        box.pack(fill="both", expand=True)
        for i in range(30):
            ctk.CTkLabel(box, text=str(i)).pack()
        self._pump(0.3)
        box.show_end()
        self._pump(0.1)
        self.assertGreater(box._parent_canvas.canvasy(0), 100)
        clear(box)
        ctk.CTkLabel(box, text="nessun risultato").pack()
        self._pump(0.3)
        self.assertEqual(box._parent_canvas.canvasy(0), 0)

    def test_frames_keep_their_border_below_full_size(self):
        """All'80-90% le cornici sparivano: i campi bianchi su bianco non si vedevano."""
        import customtkinter as ctk
        from docx_ai.ui.design import set_ui_scale
        self.addCleanup(set_ui_scale, 1.0)
        for scale in (0.8, 0.9, 1.0, 1.1, 1.3, 1.6):
            set_ui_scale(scale)
            box = ctk.CTkFrame(self.root, width=120, height=60, corner_radius=8, border_width=1)
            box.pack()
            self._pump(0.1)
            self.assertTrue(box._canvas.find_withtag("border_parts"), scale)
            box.destroy()
            for height in range(28, 37):  # la riga inferiore non deve finire sotto il testo
                field = ctk.CTkEntry(self.root, width=120, height=height, border_width=1)
                field.pack()
                self.root.update()
                text = field._entry
                canvas = field._canvas
                line = max(canvas.coords(i)[3] for i in canvas.find_withtag("border_parts")
                           if canvas.type(i) == "rectangle") - 1
                self.assertLessEqual(text.winfo_y() + text.winfo_height(), line, (scale, height))
                field.destroy()

    def test_controls_are_drawn_at_their_real_size(self):
        """Fuori dal 100% i controlli erano disegnati piu' piccoli del vero: riga grigia attorno ai selettori."""
        import customtkinter as ctk
        from docx_ai.ui.design import set_ui_scale
        self.addCleanup(set_ui_scale, 1.0)
        for scale in (0.8, 0.9, 1.0, 1.1, 1.3, 1.6):
            set_ui_scale(scale)
            choice = ctk.CTkSegmentedButton(self.root, values=["Scrivi le informazioni", "Da documenti"])
            choice.pack()
            self._pump(0.1)
            for part in (choice, *choice._buttons_dict.values()):
                size = (part._apply_widget_scaling(part._current_width), part._apply_widget_scaling(part._current_height))
                self.assertEqual(size, (part.winfo_width(), part.winfo_height()), scale)
                self.assertTrue(all(isinstance(n, int) for n in size), size)
            choice.destroy()

    def test_tour_redraws_only_when_something_moves(self):
        """Al primo avvio il tour si ridisegnava a ogni controllo creato: riquadro senza testo."""
        import tkinter as tk
        from types import SimpleNamespace
        from unittest import mock
        from docx_ai.ui.tour import Tour
        self.root.geometry("400x300")
        side = tk.Frame(self.root, width=100, height=200)
        side.pack(side="left")
        self._pump(0.2)
        win = SimpleNamespace(root=self.root, sidebar=side, _ai_btn=side, _theme_btn=side, settings=mock.Mock(),
                              tabbar=SimpleNamespace(_buttons=dict.fromkeys(("report", "history", "settings"), side)))
        tour = Tour(win)
        tour.start()
        self._pump(0.3)
        with mock.patch.object(tour, "show", wraps=tour.show) as show:
            for i in range(40):
                tk.Label(self.root, text=str(i)).place(x=150, y=i * 5)
            self._pump(0.3)
            self.assertEqual(show.call_count, 0)
            side.configure(width=140)
            self._pump(0.3)
            self.assertEqual(show.call_count, 1)
        tour.end()

    def test_suggested_name_keeps_its_brackets(self):
        from docx_ai.template_tools import suggest_label
        for text, name in (("Importo stimato (€)", "Importo stimato (€)"), ("(Firma)", "Firma"), ("Luogo (", "Luogo"),
                           ("[Data]:", "Data"), ("Nome:", "Nome"), ("Totale) ", "Totale"), ("( ) Sì", "Sì"), ("()", "")):
            self.assertEqual(suggest_label(text), name, text)

    def test_repeated_notice_is_shown_once(self):
        from docx_ai.ui.widgets import Toasts
        toasts = Toasts(self.root)
        for _ in range(5):
            toasts.show("uguale")
        self.assertEqual(len(toasts._stack), 1)
        for i in range(8):
            toasts.show(f"avviso {i}")
        self.assertLessEqual(len(toasts._stack), 4)


if __name__ == "__main__":
    unittest.main()
