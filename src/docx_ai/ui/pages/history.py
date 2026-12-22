"""Storico: ricerca globale, filtri, paginazione e azioni sui rapporti."""

from __future__ import annotations

import json
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional

import customtkinter as ctk

from ...numformat import format_when
from ..design import C, FONT_FAMILY, col, font, tk_font
from ..i18n import t
from ..widgets import Card, EmptyState, button, label

PAGE_SIZE = 100
STATUS = [("all", "Tutti"), ("draft", "Bozze"), ("approved", "Approvati"), ("exported", "Esportati")]
STATUS_LABEL = {"draft": "Bozza", "approved": "Approvato", "exported": "Esportato", "failed": "Fallito"}


COLUMNS = {"id": 48, "module": 255, "status": 90, "created": 130, "desc": 400}


class HistoryPage(ctk.CTkFrame):
    def __init__(self, parent, win: Any):
        super().__init__(parent, fg_color="transparent")
        self.win = win
        self.rows: List[Dict[str, Any]] = []
        self.total = 0
        self._after: Optional[str] = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x")
        label(head, t("Storico documenti"), kind="h2").pack(side="left")
        self.count_lbl = label(head, "", muted=True)
        self.count_lbl.pack(side="left", padx=12, pady=(6, 0))
        button(head, t("Importa CSV/Excel"), self.import_table, icon_name="file-input").pack(side="right")
        button(head, t("Esporta Excel"), self.export_excel, icon_name="file-spreadsheet").pack(side="right", padx=8)

        filt = Card(self, padding=12)
        filt.pack(fill="x", pady=(10, 8))
        top = ctk.CTkFrame(filt.body, fg_color="transparent")
        top.pack(fill="x")
        f = ctk.CTkFrame(filt.body, fg_color="transparent")
        f.pack(fill="x")
        self.query = ctk.CTkEntry(top, height=34, placeholder_text=t("Cerca nei documenti compilati…  (Ctrl+F)"))
        self.status = ctk.CTkSegmentedButton(top, values=[t(lbl) for _k, lbl in STATUS], command=lambda v: self.reload())
        self.status.set(t("Tutti"))
        self.status.pack(side="right")
        self.query.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.module = ctk.CTkOptionMenu(f, values=[t("Tutti i moduli")], height=30, width=134,
                                        command=lambda v: (self._fill_fields(), self.reload()))
        self.module.grid(row=1, column=0, sticky="ew", pady=(8, 0), padx=(0, 6))
        since = t("Dal gg/mm/aaaa")  # in inglese e' piu' lungo: larghezza misurata sul testo
        self.date_from = ctk.CTkEntry(f, height=30, placeholder_text=since, width=max(112, font("body").measure(since) + 20))
        self.date_from.grid(row=1, column=1, sticky="ew", pady=(8, 0), padx=(0, 6))
        self.date_to = ctk.CTkEntry(f, height=30, placeholder_text=t("Al gg/mm/aaaa"), width=110)
        self.date_to.grid(row=1, column=2, sticky="ew", pady=(8, 0), padx=(0, 6))
        # filtro generico su un campo del modulo (es. "cliente", "tecnico", "importo"...)
        self.field_menu = ctk.CTkOptionMenu(f, values=[t("Qualsiasi campo")], height=30, width=150,
                                            command=lambda v: self.reload())
        self.field_menu.grid(row=1, column=3, sticky="ew", pady=(8, 0), padx=(0, 6))
        self.field_value = ctk.CTkEntry(f, height=30, placeholder_text=t("Valore"), width=76)
        self.field_value.grid(row=1, column=4, sticky="ew", pady=(8, 0), padx=(0, 6))
        button(f, t("Azzera"), self.clear_filters, kind="ghost", height=30).grid(row=1, column=5, pady=(8, 0))
        for c in (0, 3, 4):
            f.columnconfigure(c, weight=1)
        for e in (self.query, self.date_from, self.date_to, self.field_value):
            e.bind("<KeyRelease>", lambda ev: self._schedule(), add="+")

        # la barra delle azioni prima della tabella: con la finestra di dimensione normale la
        # tabella prendeva tutto lo spazio e i pulsanti non si vedevano
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(side="bottom", fill="x", pady=(8, 0))
        table = Card(self, padding=6)
        table.pack(fill="both", expand=True)
        cols = ("id", "module", "status", "created", "desc")
        self.tree = ttk.Treeview(table.body, columns=cols, show="headings", style="Mai.Treeview",
                                 selectmode="extended")
        for c_, title, anchor in (("id", "#", "e"), ("module", t("Modulo"), "w"), ("status", t("Stato"), "w"),
                                  ("created", t("Creato"), "w"), ("desc", t("Descrizione"), "w")):
            self.tree.heading(c_, text=title, anchor=anchor)  # type: ignore[arg-type]
            self.tree.column(c_, anchor=anchor, stretch=(c_ == "desc"))
        vsb = ctk.CTkScrollbar(table.body, command=self.tree.yview)

        def _scrolled(first: str, last: str) -> None:
            vsb.set(first, last)
            whole = float(first) <= 0.0 and float(last) >= 1.0
            if whole and vsb.winfo_manager():  # barra solo quando c'e' da scorrere
                vsb.pack_forget()
            elif not whole and not vsb.winfo_manager():
                vsb.pack(side="right", fill="y", before=self.tree)
        self.tree.configure(yscrollcommand=_scrolled)
        self.tree.pack(fill="both", expand=True)
        self._style()
        self.tree.bind("<Double-1>", lambda e: self.open_selected(), add="+")
        self.tree.bind("<Button-3>", self._context_menu, add="+")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_actions(), add="+")
        self.tree.bind("<Delete>", lambda e: self.delete_selected(), add="+")
        self.empty = EmptyState(table.body, "history", t("Nessun documento trovato"),
                                t("Compila un documento dalla scheda Compila o modifica i filtri di ricerca."))

        self.more_btn = button(bar, t("Carica altri"), self.load_more, kind="ghost")
        self.actions: List[ctk.CTkButton] = []
        for text, ic, cmd in ((t("Anteprima PDF"), "eye", self.preview), (t("Apri / modifica"), "pencil", self.open_selected),
                              (t("Duplica"), "copy", self.duplicate), (t("Versioni"), "git-compare", self.versions),
                              (t("Cartella"), "folder-open", self.open_folder), (t("Elimina"), "trash-2", self.delete_selected)):
            # "Elimina" con testo rosso ma sfondo neutro: un pulsante rosso pieno sembrerebbe
            # attivo anche quando e' disabilitato (nessun documento selezionato)
            extra = dict(text_color=C["danger"]) if ic == "trash-2" else {}
            b = button(bar, text, cmd, icon_name=ic, kind="secondary", height=30, **extra)
            b.pack(side="right", padx=(6, 0))
            self.actions.append(b)
        win.on("reports", self.reload)
        win.on("modules", self._fill_modules)
        win.on("theme", lambda m: self._style())
        win.on("scale", self._style)
        self._fill_modules()
        self.reload()

    # ------------------------------------------------------------------ stile
    def _style(self) -> None:
        s = ttk.Style(self)
        zoom = ctk.ScalingTracker.get_widget_scaling(self)  # stessa misura dei controlli intorno

        def f(size: int, *style: str) -> tuple:
            return (FONT_FAMILY, -round(size * zoom), *style)
        s.configure("Mai.Treeview", background=col("surface"), fieldbackground=col("surface"),
                    foreground=col("text"), rowheight=round(32 * zoom), borderwidth=0, font=f(13))
        s.configure("Mai.Treeview.Heading", background=col("surface_alt"), foreground=col("text_muted"),
                    font=f(12, "bold"), relief="flat", borderwidth=0)
        s.map("Mai.Treeview", background=[("selected", col("selection"))], foreground=[("selected", col("text"))])
        s.layout("Mai.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        if hasattr(self, "tree"):
            for name, width in COLUMNS.items():
                self.tree.column(name, width=round(width * zoom))
            self.tree.tag_configure("draft", foreground=col("warning"))

    def on_show(self) -> None:
        self.reload()

    def focus_search(self) -> None:
        self.query.focus_set()

    def _fill_modules(self) -> None:
        names = [t("Tutti i moduli")] + [m.name for m in self.win.modules]
        self.module.configure(values=names)
        if self.module.get() not in names:
            self.module.set(names[0])
        self._fill_fields()

    def _fill_fields(self) -> None:
        """Campi selezionabili: quelli del modulo scelto, oppure di tutti i moduli."""
        mod = next((m for m in self.win.modules if m.name == self.module.get()), None)
        mods = [mod] if mod else self.win.modules
        self._field_keys: Dict[str, str] = {}
        for m in mods:
            for k, spec in (m.schema or {}).get("properties", {}).items():
                if k not in self._field_keys.values():
                    lbl = (spec or {}).get("title") or k.replace("_", " ").capitalize()
                    # due campi diversi con lo stesso titolo in moduli diversi
                    self._field_keys[lbl if lbl not in self._field_keys else f"{lbl} ({k})"] = k
        values = [t("Qualsiasi campo")] + list(self._field_keys)
        self.field_menu.configure(values=values)
        if self.field_menu.get() not in values:
            self.field_menu.set(values[0])

    def _field_filter(self) -> dict:
        value = self.field_value.get().strip()
        if not value:
            return {}
        key = getattr(self, "_field_keys", {}).get(self.field_menu.get(), "")
        return {key: value}  # chiave vuota = cerca il valore in qualsiasi campo

    def clear_filters(self) -> None:
        for e in (self.query, self.date_from, self.date_to, self.field_value):
            if e.get():  # svuotando un campo gia' vuoto spariva il suggerimento grigio
                e.delete(0, "end")
        self.field_menu.set(t("Qualsiasi campo"))
        self.status.set(t("Tutti"))
        self.module.set(t("Tutti i moduli"))
        self.reload()

    def _schedule(self) -> None:
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(250, self.reload)

    @staticmethod
    def _iso(text: str) -> Optional[str]:
        text = text.strip()
        if not text:
            return None
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return time.strftime("%Y-%m-%d", time.strptime(text, fmt))
            except ValueError:
                continue
        return None

    def _filters(self) -> Dict[str, Any]:
        status = dict((t(lbl), k) for k, lbl in STATUS).get(self.status.get(), "all")
        mod = next((m for m in self.win.modules if m.name == self.module.get()), None)
        return dict(query=self.query.get(), status=None if status == "all" else status,
                    module_id=mod.id if mod else None, date_from=self._iso(self.date_from.get()),
                    date_to=self._iso(self.date_to.get()),
                    field_filters=self._field_filter())

    def reload(self) -> None:
        for e in (self.date_from, self.date_to):  # data non valida: evidenziata, non ignorata in silenzio
            bad = bool(e.get().strip()) and self._iso(e.get()) is None
            e.configure(border_color=C["danger"] if bad else C["border"])
        self.rows, self.total = self.win.db.search_reports(limit=PAGE_SIZE, offset=0, **self._filters())
        self._render(clear=True)

    def load_more(self) -> None:
        more, self.total = self.win.db.search_reports(limit=PAGE_SIZE, offset=len(self.rows), **self._filters())
        self.rows.extend(more)
        self._render(clear=False, new=more)

    def _render(self, clear: bool, new: Optional[List[Dict[str, Any]]] = None) -> None:
        if clear:
            self.tree.delete(*self.tree.get_children())
        for r in (self.rows if clear else new or []):
            desc = (r.get("input_description") or "").replace("\n", " ")
            self.tree.insert("", "end", iid=str(r["id"]), tags=(r.get("status"),), values=(
                r["id"], r.get("module"), t(STATUS_LABEL.get(r.get("status"), r.get("status") or "")),
                format_when(r.get("created_at")), desc[:160]))
        self.count_lbl.configure(text=t("{n} di {total} documenti", n=len(self.rows), total=self.total))
        if self.total > len(self.rows):
            self.more_btn.pack(side="left")
        else:
            self.more_btn.pack_forget()
        if not self.rows:
            self.tree.configure(show="")  # senza righe le intestazioni finivano sotto l'icona
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self.tree.configure(show="headings")
            self.empty.place_forget()
        self._update_actions()

    # ------------------------------------------------------------------ azioni
    def _selected(self) -> List[Dict[str, Any]]:
        ids = {int(i) for i in self.tree.selection()}
        return [r for r in self.rows if r["id"] in ids]

    def _update_actions(self) -> None:
        state = "normal" if self.tree.selection() else "disabled"
        for b in self.actions:
            b.configure(state=state)

    def _context_menu(self, event) -> None:
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        m = tk.Menu(self, tearoff=0, font=tk_font("Segoe UI", 9))
        for text, cmd in ((t("Anteprima PDF"), self.preview), (t("Apri / modifica"), self.open_selected),
                          (t("Duplica"), self.duplicate), (t("Versioni"), self.versions),
                          (t("Apri cartella"), self.open_folder), (t("Esporta selezionati in Excel"),
                                                                   lambda: self.export_excel(selected=True)),
                          (t("Elimina"), self.delete_selected)):
            m.add_command(label=text, command=cmd)
        m.tk_popup(event.x_root, event.y_root)

    def preview(self) -> None:
        sel = self._selected()
        if not sel:
            return
        pdf = sel[0].get("output_pdf_path")
        if not pdf or not Path(pdf).is_file():
            self.win.toast(t("Questo documento non ha ancora un PDF: approvalo per esportarlo."), "info")
            return
        from ..dialogs.pdf_preview import PdfPreview
        PdfPreview(self.win.root, Path(pdf), win=self.win)

    def open_folder(self) -> None:
        sel = self._selected()
        p = sel[0].get("output_json_path") if sel else None
        if p and Path(p).exists():
            self.win.open_path(Path(p).parent)
        else:
            self.win.toast(t("Cartella di esportazione non disponibile."), "warning")

    def open_selected(self) -> None:
        sel = self._selected()
        if not sel:
            return
        r = self.win.db.get_report(sel[0]["id"])
        if r is None:
            return
        if r.get("status") == "draft":
            self.win.page("report").resume_draft(r["id"])
            return
        mod = next((m for m in self.win.modules if m.id == r.get("module_id")), None)
        if mod is None:
            self.win.toast(t("Il modulo di questo documento non esiste più."), "error")
            return
        from ..dialogs.review import ReviewDialog
        data = json.loads(r.get("final_json") or r.get("draft_json") or "{}")
        dlg = ReviewDialog(self.win, mod, None, data, description=r.get("input_description") or "",
                           notes=r.get("review_notes") or "", title=t("Modifica documento #{id}", id=r["id"]),
                           approve_text=t("Salva nuova versione e riesporta"))
        result = dlg.wait()
        if result is None:
            return
        notes = result.pop("__review_notes__", "")
        self.win.reports.update_approved(r["id"], result, t("Modifica dopo l'approvazione"))
        self.win.db.update_report(r["id"], review_notes=notes)

        def work():
            try:
                self.win.reports.finalize_exports(r["id"], mod)
                self.after(0, lambda: (self.win.emit("reports"),
                                       self.win.toast(t("Nuova versione salvata ed esportata."), "success")))
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda e=exc: self.win.toast(t("Esportazione non riuscita: {e}", e=e), "error"))
        threading.Thread(target=work, daemon=True).start()

    def duplicate(self) -> None:
        sel = self._selected()
        if not sel:
            return
        new_id = self.win.reports.duplicate_report(sel[0]["id"])
        self.win.emit("reports")
        self.win.toast(t("Creata la bozza #{id} come copia.", id=new_id), "success",
                       action=(t("Apri"), lambda: self.win.page("report").resume_draft(new_id)))

    def versions(self) -> None:
        sel = self._selected()
        if sel:
            from ..dialogs.versions import VersionsDialog
            VersionsDialog(self.win, sel[0]["id"])

    def delete_selected(self) -> None:
        sel = self._selected()
        one = len(sel) == 1
        if not sel or not messagebox.askyesno(
                t("Elimina documenti"),
                t("Eliminare il documento dallo storico? I file già esportati restano su disco.") if one else
                t("Eliminare {n} documenti dallo storico? I file già esportati restano su disco.", n=len(sel)),
                parent=self.win.root, icon="warning"):
            return
        for r in sel:
            self.win.db.delete_report(r["id"])
        self.win.emit("reports")
        self.win.toast(t("Documento eliminato.") if one else t("{n} documenti eliminati.", n=len(sel)), "success")

    def export_excel(self, selected: bool = False) -> None:
        if selected:
            rows = [self.win.db.get_report(r["id"]) for r in self._selected()]
        else:
            rows, _n = self.win.db.search_reports(limit=100000, **self._filters())
        rows = [r for r in rows if r]
        if not rows:
            self.win.toast(t("Nessun documento da esportare con i filtri attuali."), "warning")
            return
        dest = filedialog.asksaveasfilename(
            parent=self.win.root, defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialfile=f"{t('Riepilogo_documenti')}_{time.strftime('%Y%m%d')}.xlsx")
        if not dest:
            return
        from ...exporters.summary_xlsx import export_summary
        f = self._filters()
        period = " - ".join(format_when(x) for x in (f["date_from"], f["date_to"]) if x)
        try:
            export_summary(rows, Path(dest), title=t("Riepilogo documenti {p}", p=period).strip())
        except PermissionError:
            self.win.toast(t("Impossibile scrivere il file: se è aperto in Excel chiudilo e riprova."), "error")
            return
        except Exception as exc:  # noqa: BLE001
            self.win.toast(t("Esportazione non riuscita: {e}", e=exc), "error")
            return
        self.win.toast(t("Esportato 1 documento in Excel.") if len(rows) == 1 else
                       t("Esportati {n} documenti in Excel.", n=len(rows)), "success",
                       action=(t("Apri"), lambda: self.win.open_path(dest)))

    def import_table(self) -> None:
        mod = self.win.require_module()
        if mod is None:
            return
        from ..dialogs.table_import import TableImportDialog
        TableImportDialog(self.win, mod)
