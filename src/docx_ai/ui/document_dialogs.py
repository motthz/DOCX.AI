"""Dialogs for the 4 AI document features:
- DocumentCreationDialog
- DocumentModificationDialog
- AuditDialog
- SmartFillDialog
"""

from __future__ import annotations

import json
import logging
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from typing import Any, Callable, Dict, List, Optional

from ..docintelligence import (
    AuditEngine,
    AuditReport,
    DocumentGenerator,
    DocumentLoader,
    DocumentModifier,
    ModifiedDocument,
    ModificationRequest,
    RulesManager,
    SmartFillEngine,
    SmartFillResult,
    SourceRef,
)
from ..module_manager import LoadedModule, ModuleManager
from ..llm import field_semantics as fs
from ..numformat import enum_label, format_number, parse_number, shown_day, stored_day
from .design import col
from .i18n import current_language, shown_hint, t
from .theme import COLORS, FONTS, RoundedCard, ModernTheme, apply_theme, center_window, dialog_keys, px


LOG = logging.getLogger(__name__)


# =============================================================
# HELPERS
# =============================================================
class OperationCancelled(Exception):
    """L'utente ha premuto Annulla."""


class _BackgroundWorker(tk.Toplevel):
    """Finestra di avanzamento con Annulla.

    Esegue ``target(progress_cb=...)`` in un thread e poi chiama ``on_done(result, error)``
    nell'interfaccia. Annulla (o la X) chiude subito: il lavoro si ferma al primo
    avanzamento e il suo risultato viene scartato.
    """

    def __init__(self, master, title: str, message: str, target: Callable, on_done: Callable):
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        apply_theme(self)
        self.configure(bg=COLORS["card_bg"])
        center_window(self, 460, 200)
        self.transient(master)
        self._owner = master
        self._on_done = on_done
        self._target = target
        self._cancelled = False
        self._closed = False

        frame = tk.Frame(self, bg=COLORS["card_bg"])
        frame.pack(fill="both", expand=True, padx=18, pady=18)
        tk.Label(frame, text=title, font=FONTS["h2"], fg=COLORS["text"],
                 bg=COLORS["card_bg"], anchor="w").pack(fill="x")
        self.status_var = tk.StringVar(value=message)
        tk.Label(frame, textvariable=self.status_var, font=FONTS["body"],
                 fg=COLORS["muted"], bg=COLORS["card_bg"],
                 anchor="w", justify="left", wraplength=400).pack(fill="x", pady=(10, 14))
        ttk.Button(frame, text="Annulla", style="Secondary.TButton",
                   command=self._on_cancel).pack(side="bottom", anchor="e")
        self.pb = ttk.Progressbar(frame, mode="indeterminate")
        self.pb.pack(fill="x", pady=(0, 14))
        self.pb.start(12)
        dialog_keys(self, self._on_cancel)
        self.update_idletasks()
        try:
            self.wait_visibility()
            self.grab_set()
            self.focus_set()
        except tk.TclError:
            pass
        threading.Thread(target=self._run, daemon=True).start()

    def _on_cancel(self) -> None:
        self._cancelled = True
        self._finish(None, OperationCancelled())

    def _post(self, fn: Callable[[], None]) -> None:
        try:
            self._owner.after(0, fn)
        except (tk.TclError, RuntimeError):
            pass  # finestra principale chiusa nel frattempo

    def _progress(self, msg: str) -> None:
        if self._cancelled:
            raise OperationCancelled()

        def show() -> None:
            if not self._closed:
                self.status_var.set(msg)
        self._post(show)

    def _run(self) -> None:
        result: Any = None
        error: Optional[BaseException] = None
        try:
            result = self._target(progress_cb=self._progress)
        except OperationCancelled:
            return
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Worker error")
            error = exc
        self._post(lambda: self._finish(result, error))

    def _finish(self, result: Any, error: Optional[BaseException]) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.pb.stop()
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass
        try:
            if self._owner.winfo_exists():
                self._on_done(result, error)
        except Exception as exc:  # noqa: BLE001
            # un errore qui lasciava la finestra "in elaborazione" senza nessun messaggio
            LOG.exception("Completamento operazione")
            try:
                messagebox.showerror("Errore", t("Operazione non completata: {e}", e=exc), parent=self._owner)
            except tk.TclError:
                pass


def _rows(win: tk.Misc, normal: int, small: int) -> int:
    """Righe minime di un riquadro: sugli schermi bassi (1280x720, o 1920x1080 al 150%) meno,
    o la parte in fondo alla finestra restava tagliata."""
    return small if win.winfo_screenheight() < px(win, 760) else normal


class _ToolWindow(tk.Toplevel):
    """Base delle finestre "Documenti AI": Esc, conferma se il risultato non e' salvato,
    stato coerente dopo un errore o un annullamento."""

    def __init__(self, master, title: str, size: tuple, minsize: tuple):
        super().__init__(master)
        apply_theme(self)
        self.title(title)
        self.minsize(*(min(m, int(s * 0.88)) for m, s in
                       zip((px(self, v) for v in minsize), (self.winfo_screenwidth(), self.winfo_screenheight()))))
        center_window(self, *size)
        self.transient(master)
        self._unsaved = False
        self.lbl_status: tk.Label
        self.btn_save: ttk.Button
        dialog_keys(self, self.request_close)

    def request_close(self) -> None:
        if self._unsaved and not messagebox.askyesno(
                "Risultato non salvato", "Chiudere senza salvare il risultato?", parent=self):
            return
        self.destroy()

    def _start(self, status: str) -> None:
        self.lbl_status.configure(text="⏳  " + status)
        self.btn_save.configure(state="disabled")

    def _failed(self, title: str, err: BaseException) -> None:
        """Errore o annullamento: lo stato non resta "in corso" e un risultato precedente
        si puo' ancora salvare."""
        cancelled = isinstance(err, OperationCancelled)
        self.lbl_status.configure(text=t("Operazione annullata.") if cancelled else t("Operazione non riuscita."))
        self.btn_save.configure(state="normal" if self._unsaved else "disabled")
        if not cancelled:
            messagebox.showerror(title, str(err), parent=self)


# =============================================================
# 1) DOCUMENT CREATION
# =============================================================
def _pages(n: int) -> str:
    return t("1 pagina") if n == 1 else t("{n} pagine", n=n)


def _module_choices(mm: Any) -> Dict[str, str]:
    """Nome leggibile -> identificativo dei moduli, per i menu a tendina."""
    out: Dict[str, str] = {}
    for m in mm.list_modules():
        out[m.name if m.name not in out else f"{m.name} ({m.slug})"] = m.slug
    return out


def _solid_header(win: tk.Misc, title: str, subtitle: str) -> tk.Frame:
    """Intestazione dei dialoghi documenti (tinta unita, testo che va a capo)."""
    bg = COLORS["header_start"]
    header = tk.Frame(win, bg=bg)
    header.pack(fill="x")
    tk.Label(header, text=title, fg="white", bg=bg, font=FONTS["h2"], anchor="w").pack(
        fill="x", padx=24, pady=(10, 0))
    tk.Label(header, text=subtitle, fg=COLORS["text_white_muted"], bg=bg, font=FONTS["body_sm"],
             anchor="w", justify="left", wraplength=860).pack(fill="x", padx=24, pady=(0, 10))
    return header


def _read_only(w: tk.Text) -> tk.Text:
    """Testo da consultare: si seleziona e si copia, ma non sembra modificabile."""
    def key(e: Any) -> Optional[str]:
        ctrl = bool(e.state & 0x4)
        if (ctrl and e.keysym.lower() in ("c", "a", "insert")) or e.keysym in (
                "Up", "Down", "Left", "Right", "Prior", "Next", "Home", "End", "Tab", "ISO_Left_Tab", "Escape"):
            return None
        return "break"
    w.bind("<Key>", key)
    for seq in ("<<Paste>>", "<<Cut>>", "<<Clear>>", "<<PasteSelection>>"):
        w.bind(seq, lambda e: "break")
    return w


class DocumentCreationDialog(_ToolWindow):
    def __init__(self, master,
                 generator: DocumentGenerator,
                 rules_manager: RulesManager,
                 output_dir_root: Path,
                 modules: Optional[ModuleManager] = None):
        super().__init__(master, t("Creazione documento") + " — DOCX.AI", (900, 680), (820, 600))
        self.generator = generator
        self.rules_manager = rules_manager
        self.output_dir_root = output_dir_root
        self.modules = modules
        self._last_result: Optional[tuple] = None  # (GeneratedDocument, docs)

        self.reference_folder_var = tk.StringVar()
        self.template_var = tk.StringVar()
        self.selected_module_var = tk.StringVar()

        self._build_ui()

    # --------------------------------------------------------------
    def _build_ui(self) -> None:
        _solid_header(self, t("Creazione documento"),
                      t("Crea una bozza di documento aziendale partendo dai riferimenti selezionati."))

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        # --- Input card ---
        in_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        in_card.pack(fill="x")
        in_f = in_card.content

        row = tk.Frame(in_f, bg=COLORS["card_bg"])
        row.pack(fill="x", pady=2)
        tk.Label(row, text="Cartella riferimenti:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=22, anchor="w").pack(side="left")
        ttk.Entry(row, textvariable=self.reference_folder_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row, text="Sfoglia…", style="Secondary.TButton",
                   command=self._pick_folder).pack(side="left")

        row2 = tk.Frame(in_f, bg=COLORS["card_bg"])
        row2.pack(fill="x", pady=2)
        tk.Label(row2, text="Template DOCX (opzionale):", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=22, anchor="w").pack(side="left")
        ttk.Entry(row2, textvariable=self.template_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row2, text="Sfoglia…", style="Secondary.TButton",
                   command=self._pick_template).pack(side="left")

        row3 = tk.Frame(in_f, bg=COLORS["card_bg"])
        row3.pack(fill="x", pady=2)
        tk.Label(row3, text="Modulo (per regole):", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=22, anchor="w").pack(side="left")
        self._modules: Dict[str, str] = {}
        self.modules_combo = ttk.Combobox(row3, textvariable=self.selected_module_var,
                                          state="readonly", values=[])
        self.modules_combo.pack(side="left", fill="x", expand=True)
        if self.modules:
            try:
                self._modules = _module_choices(self.modules)
                self.modules_combo["values"] = [""] + list(self._modules)
            except Exception:  # noqa: BLE001
                pass

        tk.Label(in_f, text="Descrizione del documento da creare:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], anchor="w").pack(
                     fill="x", pady=(10, 4))
        self.desc = tk.Text(in_f, height=_rows(self, 4, 2),
                            **ModernTheme.text_widget_kwargs(multiline=True))
        self.desc.pack(fill="x")

        bar = tk.Frame(in_f, bg=COLORS["card_bg"])
        bar.pack(fill="x", pady=(10, 0))
        ttk.Button(bar, text="🧠  Genera bozza", style="Primary.TButton",
                   command=self._on_generate).pack(side="right")

        # --- Output card ---
        out_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        out_card.pack(fill="both", expand=True, pady=(12, 0))
        of = out_card.content

        nb = ttk.Notebook(of)
        nb.pack(fill="both", expand=True)
        self.tab_anteprima = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_fonti = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_segnalazioni = tk.Frame(nb, bg=COLORS["card_bg"])
        nb.add(self.tab_anteprima, text=" Anteprima bozza ")
        nb.add(self.tab_fonti, text=" Fonti usate ")
        nb.add(self.tab_segnalazioni, text=" Segnalazioni ")

        self.preview_text = tk.Text(self.tab_anteprima, height=_rows(self, 3, 2),
                                    **ModernTheme.text_widget_kwargs(multiline=True))
        sb = ttk.Scrollbar(self.tab_anteprima, orient="vertical", command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.preview_text.pack(side="left", fill="both", expand=True)

        self.fonti_text = tk.Text(self.tab_fonti, height=_rows(self, 3, 2),
                                  **ModernTheme.text_widget_kwargs(multiline=True))
        sb2 = ttk.Scrollbar(self.tab_fonti, orient="vertical", command=self.fonti_text.yview)
        self.fonti_text.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.fonti_text.pack(side="left", fill="both", expand=True)

        self.segnalazioni_text = tk.Text(self.tab_segnalazioni, height=_rows(self, 3, 2),
                                         **ModernTheme.text_widget_kwargs(multiline=True))
        sb3 = ttk.Scrollbar(self.tab_segnalazioni, orient="vertical", command=self.segnalazioni_text.yview)
        self.segnalazioni_text.configure(yscrollcommand=sb3.set)
        sb3.pack(side="right", fill="y")
        self.segnalazioni_text.pack(side="left", fill="both", expand=True)

        for w in (self.fonti_text, self.segnalazioni_text):
            _read_only(w)

        # Bottom
        bottom = tk.Frame(body, bg=COLORS["bg"])
        bottom.pack(fill="x", side="bottom", pady=(10, 0), before=out_card)
        self.lbl_status = tk.Label(bottom, text="", font=FONTS["body_sm"],
                                   fg=COLORS["muted"], bg=COLORS["bg"], anchor="w")
        self.lbl_status.pack(side="left")
        ttk.Button(bottom, text="Chiudi", style="Secondary.TButton",
                   command=self.request_close).pack(side="right", padx=(8, 0))
        self.btn_save = ttk.Button(bottom, text="💾  Salva versione approvata",
                                   style="Primary.TButton", command=self._on_save,
                                   state="disabled")
        self.btn_save.pack(side="right")

    def _pick_folder(self) -> None:
        f = filedialog.askdirectory(parent=self, title="Seleziona cartella riferimenti")
        if f:
            self.reference_folder_var.set(f)

    def _pick_template(self) -> None:
        f = filedialog.askopenfilename(
            parent=self, title="Seleziona template DOCX",
            filetypes=[("Documenti Word", "*.docx")],
        )
        if f:
            self.template_var.set(f)

    # --------------------------------------------------------------
    def _on_generate(self) -> None:
        desc = self.desc.get("1.0", "end-1c").strip()
        folder = self.reference_folder_var.get().strip()
        template = self.template_var.get().strip()
        if not desc:
            messagebox.showwarning("Input obbligatorio",
                                   "Inserisci una descrizione del documento da creare.",
                                   parent=self)
            return
        if not folder:
            if not messagebox.askyesno(
                "Nessun riferimento",
                "Nessuna cartella riferimenti selezionata. Vuoi procedere comunque?",
                parent=self,
            ):
                return
        mod_slug = self._modules.get(self.selected_module_var.get(), "")
        loaded_mod: Optional[LoadedModule] = None
        if mod_slug and self.modules:
            try:
                loaded_mod = self.modules.load_module(mod_slug)
            except Exception:  # noqa: BLE001
                loaded_mod = None

        def _worker(progress_cb=None):
            return self.generator.generate(
                user_description=desc,
                reference_folder=Path(folder) if folder else None,
                reference_files=None,
                template_docx=Path(template) if template else None,
                module=loaded_mod,
                progress_cb=progress_cb or (lambda m: None),
            )

        def _done(res, err):
            if err:
                self._failed("Errore generazione", err)
                return
            self._unsaved = True
            gen, docs = res
            self._last_result = (gen, docs)
            self.preview_text.delete("1.0", "end")
            self.preview_text.insert("1.0", gen.body_markdown)
            # Highlight [DA DEFINIRE]
            try:
                self.preview_text.tag_configure("missing", background=col("warning_soft"),
                                                foreground=col("warning"))
                idx = "1.0"
                while True:
                    idx = self.preview_text.search("[DA DEFINIRE]", idx, nocase=1,
                                                   stopindex="end")
                    if not idx:
                        break
                    end = f"{idx}+12c"
                    self.preview_text.tag_add("missing", idx, end)
                    idx = end
            except Exception:  # noqa: BLE001
                pass
            self.fonti_text.delete("1.0", "end")
            lines = [t("Documenti analizzati: {n}", n=len(docs)), ""]
            for d in docs:
                lines.append(f"• {d.path.name}" + (" — " + _pages(d.pages_count) if d.pages_count else ""))
                if d.used_ocr:
                    lines[-1] += " [OCR]"
            lines.append("")
            lines.append(t("Fonti usate per l'output:"))
            if gen.sources:
                for s in gen.sources:
                    lines.append(f"- {s.to_display()}")
            else:
                lines.append(t("(nessuna tracciata)"))
            self.fonti_text.insert("1.0", "\n".join(lines))
            self.segnalazioni_text.delete("1.0", "end")
            if gen.placeholders_found:
                self.segnalazioni_text.insert("1.0",
                    "⚠  " + t("Dati mancanti con [DA DEFINIRE] nelle sezioni:") + "\n\n" +
                    "\n".join(f"• {p}" for p in gen.placeholders_found),
                )
            else:
                self.segnalazioni_text.insert(
                    "1.0", t("Nessun placeholder [DA DEFINIRE] rilevato.\n\n"
                             "Verifica comunque la bozza prima di approvare.")
                )
            self.btn_save.configure(state="normal")
            self.lbl_status.configure(
                text="✓  " + t("Bozza generata — documenti analizzati: {n}", n=len(docs)))
        self._start(t("Elaborazione in corso…"))
        _BackgroundWorker(
            self, "Generazione bozza", "Avvio generazione documento…",
            target=_worker, on_done=_done,
        )

    # --------------------------------------------------------------
    def _on_save(self) -> None:
        if not self._last_result:
            return
        target = filedialog.askdirectory(
            parent=self, title="Salva documento approvato in…",
            initialdir=str(self.output_dir_root),
        )
        if not target:
            return
        gen, docs = self._last_result
        gen.body_markdown = self.preview_text.get("1.0", "end-1c")  # con le correzioni dell'utente
        try:
            paths = self.generator.save_approved(gen, Path(target))
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Salvataggio fallito")
            messagebox.showerror("Errore salvataggio", str(exc), parent=self)
            return
        self._unsaved = False
        names = "\n".join(p.name for p in paths.values())
        messagebox.showinfo(
            "Salvato",
            t("Documento approvato salvato in:\n{d}\n\nFile creati:\n{f}", d=target, f=names),
            parent=self,
        )


# =============================================================
# 2) DOCUMENT MODIFICATION
# =============================================================
class DocumentModificationDialog(_ToolWindow):
    def __init__(self, master,
                 modifier: DocumentModifier,
                 loader: DocumentLoader,
                 output_dir_root: Path):
        super().__init__(master, t("Modifica documento") + " — DOCX.AI", (1000, 720), (900, 640))
        self.modifier = modifier
        self.loader = loader
        self.output_dir_root = output_dir_root
        self._last_modified: Optional[ModifiedDocument] = None
        self._last_path: Optional[Path] = None
        self._last_doc = None
        self._callig_handwriting_fonts: List[str] = []

        self.source_var = tk.StringVar()
        self.req_template_var = tk.StringVar(value=t("— Scegli una modifica frequente —"))
        self.callig_enable_var = tk.BooleanVar(value=False)
        self.callig_font_var = tk.StringVar(value="")
        self._discover_calligraphic_fonts()
        self._build_ui()

    # --------------------------------------------------------------
    def _discover_calligraphic_fonts(self) -> None:
        """Solo i caratteri davvero installati: un nome assente veniva scritto nel documento
        e Word lo sostituiva con un carattere normale, senza avvisare."""
        candidates = ("Segoe Script", "Bradley Hand ITC", "Lucida Handwriting", "Vivaldi", "Freestyle Script",
                      "French Script MT", "Mistral", "Brush Script MT", "Monotype Corsiva", "Ink Free",
                      "Segoe Print", "Gigi", "Comic Sans MS")
        installed = {f.lower() for f in tkfont.families(self)}
        self._callig_handwriting_fonts = [c for c in candidates if c.lower() in installed]
        if self._callig_handwriting_fonts:
            self.callig_font_var.set(self._callig_handwriting_fonts[0])

    def _build_ui(self) -> None:
        _solid_header(self, t("Modifica documento"),
                      t("Carica un documento o una scansione, descrivi le modifiche e genera la nuova versione."))

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        in_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        in_card.pack(fill="x")
        inf = in_card.content

        r1 = tk.Frame(inf, bg=COLORS["card_bg"])
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="File sorgente:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=18, anchor="w").pack(side="left")
        ttk.Entry(r1, textvariable=self.source_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r1, text="Sfoglia…", style="Secondary.TButton",
                   command=self._pick_source).pack(side="left")
        self.btn_load = ttk.Button(r1, text="Carica", style="Secondary.TButton",
                                   command=self._on_load)
        self.btn_load.pack(side="left", padx=(8, 0))

        # Badge OCR / stato
        self.load_badge_lbl = tk.Label(inf, text="",
                                       bg=COLORS["card_bg"], fg=COLORS["muted"],
                                       font=("Segoe UI", 9, "bold"))
        self._source_row = r1

        tk.Label(inf, text="Modifiche da fare (una per riga):",
                 font=FONTS["body_bold"], fg=COLORS["text"],
                 bg=COLORS["card_bg"], anchor="w").pack(fill="x", pady=(10, 2))
        # Template richieste (suggerimenti veloci per scansioni)
        rtpl_row = tk.Frame(inf, bg=COLORS["card_bg"])
        rtpl_row.pack(fill="x", pady=(0, 4))
        ttk.Label(rtpl_row, text="💡  Suggerimenti:",
                  background=COLORS["card_bg"], foreground=COLORS["muted"],
                  ).pack(side="left")
        tpl_values = [
            t("— Scegli una modifica frequente —"),
            t("Rimuovi questa scritta a mano: <INSERISCI TESTO>"),
            t("Aggiungi scritta (stesso stile calligrafico): <INSERISCI TESTO>"),
            t("Riscrivi come testo formattato, rimuovendo note scritte a mano"),
            t("Integra le note a mano nel testo del modulo, mantenendo lo schema"),
            t("Cancella tutti i timbri e le firme a mano, lascia solo testo stampato"),
            t("Copia i valori dalla tabella di sinistra nei campi corrispondenti"),
        ]
        self.req_template_cmb = ttk.Combobox(
            rtpl_row, values=tpl_values, textvariable=self.req_template_var,
            state="readonly", width=54,
        )
        self.req_template_cmb.pack(side="left", fill="x", expand=True, padx=(8, 8))
        ttk.Button(rtpl_row, text="Aggiungi",
                   style="Secondary.TButton",
                   command=self._on_append_req_template,
                   ).pack(side="right")

        self.req_text = tk.Text(inf, height=_rows(self, 3, 2),
                                **ModernTheme.text_widget_kwargs(multiline=True))
        self.req_text.pack(fill="x")

        bbar = tk.Frame(inf, bg=COLORS["card_bg"])
        bbar.pack(fill="x", pady=(10, 0))
        ttk.Button(bbar, text="🧠  Genera versione modificata",
                   style="Primary.TButton", command=self._on_modify).pack(side="right")

        out_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        out_card.pack(fill="both", expand=True, pady=(12, 0))
        of = out_card.content
        nb = ttk.Notebook(of)
        nb.pack(fill="both", expand=True)
        self.tab_orig = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_new = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_diff = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_riassunto = tk.Frame(nb, bg=COLORS["card_bg"])
        nb.add(self.tab_orig, text=" 📄 Originale ")
        nb.add(self.tab_new, text=" ✨ Nuova versione ")
        nb.add(self.tab_diff, text=" 🔄 Confronto ")
        nb.add(self.tab_riassunto, text=" 📋 Riassunto modifiche ")

        orig_btn_bar = tk.Frame(self.tab_orig, bg=COLORS["card_bg"])
        orig_btn_bar.pack(side="bottom", fill="x", padx=6, pady=(0, 4))
        orig_wrap = tk.Frame(self.tab_orig, bg=COLORS["card_bg"])
        orig_wrap.pack(fill="both", expand=True, padx=6, pady=6)
        self.orig_txt = self._make_text(orig_wrap)
        ttk.Button(orig_btn_bar,
                   text="➕  Aggiungi selezione alle modifiche",
                   style="Secondary.TButton",
                   command=self._on_add_orig_selection_to_reqs,
                   ).pack(side="right")
        tk.Label(orig_btn_bar,
                 text="Vuoi cambiare un punto preciso? Selezionalo qui sopra e aggiungilo.",
                 bg=COLORS["card_bg"], fg=COLORS["muted"], justify="left", anchor="w", wraplength=420,
                 font=FONTS["body_sm"]).pack(side="left", fill="x", expand=True)

        self.new_txt = self._make_text(self.tab_new)
        self.diff_txt = self._make_text(self.tab_diff)
        self.riass_txt = self._make_text(self.tab_riassunto)
        for w in (self.orig_txt, self.diff_txt, self.riass_txt):
            _read_only(w)
        self._nb = nb

        bottom = tk.Frame(body, bg=COLORS["bg"])
        bottom.pack(fill="x", side="bottom", pady=(10, 0), before=out_card)

        right_btns = tk.Frame(bottom, bg=COLORS["bg"])
        right_btns.pack(side="right")
        # Calligrafia export
        callig_row = tk.Frame(bottom, bg=COLORS["bg"])
        callig_row.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(callig_row, text="✍️  Applica font calligrafico in output:",
                        variable=self.callig_enable_var,
                        state="normal" if self._callig_handwriting_fonts else "disabled",
                        ).pack(side="left")
        if self._callig_handwriting_fonts:
            self.callig_cmb = ttk.Combobox(
                callig_row, values=self._callig_handwriting_fonts,
                textvariable=self.callig_font_var, width=22, state="readonly",
            )
        else:
            self.callig_cmb = ttk.Combobox(
                callig_row, values=[], state="disabled", width=22,
            )
        self.callig_cmb.pack(side="left", padx=(8, 0))

        self.lbl_status = tk.Label(bbar, text="", font=FONTS["body_sm"],
                                   fg=COLORS["muted"], bg=COLORS["card_bg"], anchor="w")
        self.lbl_status.pack(side="left")
        ttk.Button(right_btns, text="Chiudi", style="Secondary.TButton",
                   command=self.request_close).pack(side="right", padx=(8, 0))
        self.btn_save = ttk.Button(right_btns, text="💾  Salva nuova versione",
                                   style="Primary.TButton", command=self._on_save,
                                   state="disabled")
        self.btn_save.pack(side="right")

    def _on_append_req_template(self) -> None:
        v = self.req_template_var.get() or ""
        if not v or v.startswith("—"):
            return
        try:
            cur = self.req_text.get("1.0", "end-1c") or ""
            sep = "\n" if (cur and not cur.endswith("\n")) else ""
            self.req_text.insert("end", sep + v)
            self.req_text.see("end")
            self.req_text.focus_set()
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Append template richieste fallito: %s", exc)

    def _on_add_orig_selection_to_reqs(self) -> None:
        try:
            sel = self.orig_txt.get("sel.first", "sel.last") or ""
        except Exception:  # noqa: BLE001
            sel = ""
        if not sel:
            messagebox.showinfo(
                "Selezione vuota",
                "Seleziona prima una porzione di testo nel tab 📄 Originale.",
                parent=self,
            )
            return
        # Evidenzia con tag giallo
        try:
            self.orig_txt.tag_remove("hl", "1.0", "end")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.orig_txt.tag_configure("hl", background=col("warning_soft"), foreground=col("warning"))
            self.orig_txt.tag_add("hl", "sel.first", "sel.last")
        except Exception:  # noqa: BLE001
            pass
        # Appendi a richieste
        selection_short = sel.strip().replace("\n", " ⏎ ")
        if len(selection_short) > 120:
            selection_short = selection_short[:117] + "…"
        append_line = (
            t("Modifica: \"{s}\" → [DESCRIVI QUI COSA VUOI CAMBIARE]", s=selection_short)
        )
        try:
            cur = self.req_text.get("1.0", "end-1c") or ""
            sep = "\n" if (cur and not cur.endswith("\n")) else ""
            self.req_text.insert("end", sep + append_line + "\n")
            self.req_text.see("end")
            # Sposta focus a richieste e seleziona il prompt
            self.req_text.focus_set()
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Aggiungi selezione a richieste fallito: %s", exc)
        self.lbl_status.configure(
            text="✓  " + t("Aggiunta selezione ({n} caratteri) alle richieste.", n=len(sel)))

    @staticmethod
    def _make_text(parent) -> tk.Text:
        t = tk.Text(parent, height=_rows(parent, 3, 2), **ModernTheme.text_widget_kwargs(multiline=True))
        sb = ttk.Scrollbar(parent, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        return t

    def _pick_source(self):
        f = filedialog.askopenfilename(
            parent=self, title="Seleziona documento sorgente",
            filetypes=[
                ("Tutti i formati supportati",
                 "*.pdf *.docx *.xlsx *.txt *.jpg *.jpeg *.png"),
                ("PDF", "*.pdf"), ("Word", "*.docx"), ("Excel", "*.xlsx"),
                ("Testo", "*.txt"), ("Immagini / Scansioni", "*.jpg *.jpeg *.png"),
            ],
        )
        if f:
            self.source_var.set(f)
            self.load_badge_lbl.pack_forget()
            self._on_load()  # prima serviva anche "Carica": senza, si modificava il documento precedente

    def _on_load(self, then: Optional[Callable[[], None]] = None) -> None:
        p = self.source_var.get().strip().strip('"')
        if not p:
            messagebox.showwarning("Carica prima", "Scegli un documento sorgente.", parent=self)
            return
        path = Path(p)
        if not path.is_file():
            messagebox.showerror("Errore", t("File non trovato:\n{f}", f=path), parent=self)
            return

        def _done(doc, err):
            if err:
                self._failed("Errore", err)
                return
            self._show_loaded(path, doc)
            if then is not None:
                then()
        self._start(t("Lettura del documento…"))
        _BackgroundWorker(self, t("Lettura del documento"), path.name,
                          target=lambda progress_cb=None: self.loader.load_file(path), on_done=_done)

    def _show_loaded(self, path: Path, doc: Any) -> None:
        self._last_doc, self._last_path = doc, path
        # il risultato del documento precedente non va salvato con il nome di quello nuovo
        self._last_modified = None
        self._unsaved = False
        for box in (self.new_txt, self.diff_txt, self.riass_txt):
            box.delete("1.0", "end")
        pages = doc.pages_count or 0
        self.lbl_status.configure(text="✓  " + t("Caricato: {f}", f=path.name) + (f" ({_pages(pages)})" if pages else ""))
        if getattr(doc, "used_ocr", False) or path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            self.load_badge_lbl.configure(
                text=("📷  [OCR applicato] Testo estratto da scansione/immagine — "
                      "controlla che non ci siano errori di battitura prima di modificare."),
                fg=COLORS["success_800"], bg=COLORS["success_50"], padx=10, pady=4)
            self.load_badge_lbl.pack(fill="x", pady=(4, 0), anchor="w", after=self._source_row)
        else:
            self.load_badge_lbl.pack_forget()
        self.orig_txt.delete("1.0", "end")
        self.orig_txt.insert("1.0", getattr(doc, "full_text", None) or t("(nessun testo estratto)"))

    def _on_modify(self):
        typed = self.source_var.get().strip().strip('"')
        if self._last_doc is None or (typed and Path(typed) != self._last_path):
            self._on_load(then=self._on_modify)
            return
        req_raw = self.req_text.get("1.0", "end-1c").strip()
        if not req_raw:
            messagebox.showwarning("Modifica vuota",
                                   "Inserisci almeno una modifica da applicare.",
                                   parent=self)
            return
        if re.search(r"<INSERISCI TESTO>|<INSERT TEXT>|\[(?:DESCRIVI QUI|DESCRIBE HERE)[^\]]*\]", req_raw):
            messagebox.showwarning("Richiesta da completare",
                                   "Sostituisci le parti tra < > o [ ] con il testo o la modifica che vuoi.",
                                   parent=self)
            self.req_text.focus_set()
            return
        requests = [ModificationRequest(instruction=r.strip())
                    for r in req_raw.splitlines() if r.strip()]
        def _worker(progress_cb=None):
            return self.modifier.modify(self._last_doc, requests,
                                        progress_cb=progress_cb or (lambda m: None))
        def _done(res, err):
            if err:
                self._failed("Errore modifica", err)
                return
            self._unsaved = True
            mod = res
            self._last_modified = mod
            self.new_txt.delete("1.0", "end"); self.new_txt.insert("1.0", mod.modified_text)
            self.riass_txt.delete("1.0", "end")
            lines = [t("RIEPILOGO MODIFICHE:")]
            lines += [f"- {c}" for c in mod.changes_summary] or [t("(nessuno)")]
            if mod.warnings:
                lines += ["", t("AVVERTENZE:")] + [f"• {w}" for w in mod.warnings]
            self.riass_txt.insert("1.0", "\n".join(lines))
            # Diff
            self.diff_txt.delete("1.0", "end")
            try:
                self.diff_txt.tag_configure("rem", background=col("danger_soft"), foreground=col("danger"))
                self.diff_txt.tag_configure("add", background=col("success_soft"), foreground=col("success"))
                for kind, line in mod.diff_lines():
                    tag = "rem" if kind == "-" else "add"
                    prefix = "— " if kind == "-" else "+ "
                    self.diff_txt.insert("end", prefix + line + "\n", tag)
            except Exception:  # noqa: BLE001
                self.diff_txt.insert("1.0", t("(confronto non disponibile)"))
            self.btn_save.configure(state="normal")
            self._nb.select(self.tab_new)
            self.lbl_status.configure(text="✓  " + t("Bozza di modifica generata"))
        self._start(t("Applicazione modifiche…"))
        _BackgroundWorker(self, t("Modifica documento"),
                          t("Analisi e applicazione modifiche…"),
                          target=_worker, on_done=_done)

    # ================================================================
    # Calligrafia: applica font ai file DOCX/PDF esportati
    # ================================================================
    def _apply_calligraphic_font(self, paths: Dict[str, Path]) -> bool:
        """Applica il font calligrafico scelto al DOCX salvato (gli altri formati non lo
        supportano). True se e' stato applicato davvero."""
        font_name = (self.callig_font_var.get() or "").strip()
        if not self.callig_enable_var.get() or not font_name:
            return False
        # DOCX
        docx_path = paths.get("docx")
        if docx_path is not None and docx_path.is_file():
            try:
                from docx import Document as DocxDocument  # noqa: F401  (python-docx)
                doc = DocxDocument(str(docx_path))
                changed = 0
                for para in doc.paragraphs:
                    for run in para.runs:
                        try:
                            run.font.name = font_name
                            changed += 1
                        except Exception:  # noqa: BLE001
                            continue
                # Anche tabelle
                try:
                    for table in doc.tables:
                        for row in table.rows:
                            for cell in row.cells:
                                for para in cell.paragraphs:
                                    for run in para.runs:
                                        try:
                                            run.font.name = font_name
                                            changed += 1
                                        except Exception:  # noqa: BLE001
                                            continue
                except Exception:  # noqa: BLE001
                    pass
                # styles default
                try:
                    for s in doc.styles:
                        try:
                            if s.type is not None and hasattr(s, "font") and s.font is not None:
                                s.font.name = font_name
                        except Exception:  # noqa: BLE001
                            continue
                except Exception:  # noqa: BLE001
                    pass
                tmp = docx_path.with_suffix(docx_path.suffix + ".callig.tmp")
                doc.save(str(tmp))
                if tmp.is_file():
                    tmp.replace(docx_path)
                    LOG.info("DOCX %s: applicato font calligrafico %s (%d runs)",
                             docx_path.name, font_name, changed)
                    return True
                else:
                    LOG.warning("callig write fallito per %s", docx_path)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("Applicazione calligrafico DOCX fallita: %s", exc)
        return False

    def _on_save(self):
        if not self._last_modified or not self._last_path:
            return
        target = filedialog.askdirectory(
            parent=self, title="Salva nuova versione in…",
            initialdir=str(self.output_dir_root),
        )
        if not target:
            return
        self._last_modified.modified_text = self.new_txt.get("1.0", "end-1c")  # con le correzioni dell'utente
        try:
            paths = self.modifier.save_new_version(
                self._last_path, self._last_modified, Path(target),
            )
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Salvataggio fallito")
            messagebox.showerror("Errore", str(exc), parent=self)
            return
        self._unsaved = False
        # Post-process calligrafico (se abilitato)
        applied = False
        try:
            applied = self._apply_calligraphic_font(paths)
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Callig post-process fallito: %s", exc)
        names = "\n".join(p.name for p in paths.values())
        extra = ""
        if self.callig_enable_var.get():
            extra = "\n" + (t("Font calligrafico applicato: {f}", f=self.callig_font_var.get()) if applied else
                            t("Font calligrafico non applicato: è disponibile solo per i file Word (.docx)."))
        messagebox.showinfo(
            "Salvato",
            t("Nuova versione salvata in:\n{d}\n\nFile:\n{f}\n\nL'originale è rimasto intatto.",
              d=target, f=names) + extra,
            parent=self,
        )


# =============================================================
# 3) AUDIT
# =============================================================
class AuditDialog(_ToolWindow):
    def __init__(self, master,
                 audit_engine: AuditEngine,
                 output_dir_root: Path):
        super().__init__(master, t("Audit documenti") + " — DOCX.AI", (1060, 760), (960, 680))
        self.engine = audit_engine
        self.output_dir_root = output_dir_root
        self._last_report: Optional[AuditReport] = None

        self.folder_var = tk.StringVar()
        self.notes_var = tk.StringVar()
        self.sev_filter_var = tk.StringVar()

        self._build_ui()

    def _build_ui(self):
        _solid_header(self, t("Audit documenti"),
                      t("Analisi automatica di criticità, incoerenze, tracciabilità."))

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        in_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        in_card.pack(fill="x")
        inf = in_card.content

        r1 = tk.Frame(inf, bg=COLORS["card_bg"])
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="Cartella da auditare:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=22, anchor="w").pack(side="left")
        ttk.Entry(r1, textvariable=self.folder_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r1, text="Sfoglia…", style="Secondary.TButton",
                   command=self._pick).pack(side="left")

        r2 = tk.Frame(inf, bg=COLORS["card_bg"])
        r2.pack(fill="x", pady=2)
        tk.Label(r2, text="Note aggiuntive (opzionali):", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=22, anchor="w").pack(side="left")
        ttk.Entry(r2, textvariable=self.notes_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r2, text="🧠  Avvia audit", style="Primary.TButton",
                   command=self._on_start).pack(side="left")

        out_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        out_card.pack(fill="both", expand=True, pady=(12, 0))
        of = out_card.content

        summary_bar = tk.Frame(of, bg=COLORS["card_bg"])
        summary_bar.pack(fill="x", pady=(0, 8))
        self.summary_lbl = tk.Label(summary_bar, text="Nessun audit ancora eseguito.",
                                    font=FONTS["body_bold"], fg=COLORS["text"],
                                    bg=COLORS["card_bg"], anchor="w")
        self.summary_lbl.pack(side="left", fill="x", expand=True)
        tk.Label(summary_bar, text="Filtro gravità:", bg=COLORS["card_bg"],
                 fg=COLORS["muted"], font=FONTS["body_sm"]).pack(side="left", padx=(8, 4))
        self._severities = {t("Tutte"): "", t("Critica"): "CRITICO", t("Alta"): "ALTO", t("Media"): "MEDIO",
                            t("Bassa"): "BASSO", t("Osservazione"): "OSSERVAZIONE"}
        self.sev_filter_var.set(t("Tutte"))
        values = list(self._severities)
        self.cmb_sev = ttk.Combobox(summary_bar, values=values, width=16,
                                    textvariable=self.sev_filter_var, state="readonly")
        self.cmb_sev.pack(side="left")
        self.cmb_sev.bind("<<ComboboxSelected>>", lambda e: self._reload_findings())

        nb = ttk.Notebook(of)
        nb.pack(fill="both", expand=True)
        self.tab_findings = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_report = tk.Frame(nb, bg=COLORS["card_bg"])
        self.tab_q = tk.Frame(nb, bg=COLORS["card_bg"])
        nb.add(self.tab_findings, text=" Criticità ")
        nb.add(self.tab_report, text=" Report completo ")
        nb.add(self.tab_q, text=" Domande / Coerenze ")

        # Findings: treeview + details
        tv_frame = tk.Frame(self.tab_findings, bg=COLORS["card_bg"])
        det_frame = tk.Frame(self.tab_findings, bg=COLORS["card_bg"])
        det_frame.pack(fill="x", side="bottom", pady=(6, 0))
        tv_frame.pack(fill="both", expand=True)
        cols = ("sev", "title", "conf", "files")
        self.tv = ttk.Treeview(tv_frame, columns=cols, show="headings", height=_rows(self, 4, 3))
        self.tv.heading("sev", text="Gravità")
        self.tv.heading("title", text="Titolo", anchor="w")
        self.tv.heading("conf", text="Fiducia", anchor="w")
        self.tv.heading("files", text="File", anchor="w")
        self.tv.column("sev", width=px(self, 110), anchor="center")
        self.tv.column("title", width=px(self, 420))
        self.tv.column("conf", width=px(self, 180))
        self.tv.column("files", width=px(self, 240))
        self.tv.pack(side="left", fill="both", expand=True)
        sbtv = ttk.Scrollbar(tv_frame, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sbtv.set)
        sbtv.pack(side="right", fill="y")
        for tag, bg, fg in (("CRITICO", "danger_soft", "danger"), ("ALTO", "danger_soft", "text"),
                            ("MEDIO", "warning_soft", "text"), ("BASSO", "info_soft", "text"),
                            ("OSSERVAZIONE", "surface_alt", "text")):
            self.tv.tag_configure(tag, background=col(bg), foreground=col(fg))
        self.details = self._mk_txt(det_frame)
        self.tv.bind("<<TreeviewSelect>>", self._on_select)

        self.report_txt = self._mk_txt(self.tab_report)
        self.q_txt = self._mk_txt(self.tab_q)
        for w in (self.details, self.report_txt, self.q_txt):
            _read_only(w)

        bottom = tk.Frame(body, bg=COLORS["bg"])
        bottom.pack(fill="x", side="bottom", pady=(10, 0), before=out_card)
        self.lbl_status = tk.Label(bottom, text="", font=FONTS["body_sm"],
                                   fg=COLORS["muted"], bg=COLORS["bg"], anchor="w")
        self.lbl_status.pack(side="left")
        ttk.Button(bottom, text="Chiudi", style="Secondary.TButton",
                   command=self.request_close).pack(side="right", padx=(8, 0))
        self.btn_save = ttk.Button(bottom, text="💾  Esporta report",
                                   style="Primary.TButton", command=self._on_save,
                                   state="disabled")
        self.btn_save.pack(side="right")

    @staticmethod
    def _mk_txt(parent):
        t = tk.Text(parent, height=_rows(parent, 3, 2), **ModernTheme.text_widget_kwargs(multiline=True))
        sb = ttk.Scrollbar(parent, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        return t

    def _pick(self):
        f = filedialog.askdirectory(parent=self, title="Seleziona cartella da auditare")
        if f:
            self.folder_var.set(f)

    def _on_start(self):
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showwarning("Cartella mancante",
                                   "Seleziona una cartella da auditare.", parent=self)
            return
        if not Path(folder).is_dir():
            messagebox.showerror("Cartella mancante", t("Cartella non trovata:\n{f}", f=folder), parent=self)
            return
        notes = self.notes_var.get().strip()
        def _worker(progress_cb=None):
            return self.engine.audit_folder(
                Path(folder), extra_user_notes=notes or None,
                progress_cb=progress_cb or (lambda m: None),
            )
        def _done(res, err):
            if err:
                self._failed("Errore audit", err)
                return
            self._unsaved = True
            report, docs = res
            self._last_report = report
            summary = self._summary(report)
            self.summary_lbl.configure(text=summary)
            self._reload_findings()
            # Report tab
            self.report_txt.delete("1.0", "end")
            self.report_txt.insert("1.0",
                "\n".join([
                    summary,
                    "",
                    t("File analizzati: {f}", f=", ".join(report.files) or t("(nessun file)")),
                    "",
                    "=== " + t("CONTROLLI EFFETTUATI") + " ===",
                    "\n".join(f"- {c}" for c in report.controls_executed),
                    "",
                    "=== " + t("COLLEGAMENTI TRA DOCUMENTI") + " ===",
                    "\n".join(f"- {c}" for c in report.links_between_documents) or t("(nessuno)"),
                    "",
                ]),
            )
            # Q tab
            qlines = []
            for title, items in [
                (t("DOMANDE APERTE"), report.open_questions),
                (t("INCOERENZE"), report.inconsistencies),
                (t("DATI MANCANTI"), report.missing_data),
                (t("PROBLEMI TRACCIABILITÀ"), report.traceability_issues),
                (t("DOCUMENTI POTENZIALMENTE MANCANTI"), report.potentially_missing_documents),
            ]:
                qlines.append(f"=== {title} ===")
                qlines += [f"- {x}" for x in items] or [t("(nessuno)")]
                qlines.append("")
            self.q_txt.delete("1.0", "end")
            self.q_txt.insert("1.0", "\n".join(qlines))
            self.btn_save.configure(state="normal")
            self.lbl_status.configure(
                text="✓  " + t("Audit completato — criticità: {n}, file analizzati: {m}.",
                               n=len(report.findings), m=len(docs)))
        self._start(t("Analisi pacchetto documentale…"))
        _BackgroundWorker(self, t("Audit documenti"),
                          t("Avvio analisi critica dei documenti…"),
                          target=_worker, on_done=_done)

    def _severity(self, code: str) -> str:
        return next((label for label, c in self._severities.items() if c == code), code)

    def _summary(self, report: AuditReport) -> str:
        counts = [(c, sum(f.severity == c for f in report.findings)) for c in self._severities.values() if c]
        found = ", ".join(f"{self._severity(c).lower()} {n}" for c, n in counts if n)
        return t("Documenti analizzati: {n}", n=report.total_documents) + "  ·  " + (
            t("Criticità per gravità: {l}", l=found) if found else t("Nessuna criticità trovata"))

    def _reload_findings(self):
        if self._last_report is None:
            return
        filt = self._severities.get(self.sev_filter_var.get(), "")
        self.tv.delete(*self.tv.get_children())
        for i, f in enumerate(self._last_report.findings):
            if filt and f.severity != filt:
                continue
            sev = f.severity
            self.tv.insert("", "end", iid=str(i), tags=(sev,),
                           values=(self._severity(sev), f.title, f.confidence,
                                   ", ".join(f.files[:2])[:80]))
        self.details.delete("1.0", "end")
        rows = self.tv.get_children()
        if rows:
            self.tv.selection_set(rows[0])  # il dettaglio della prima e' subito visibile
        else:
            self.details.insert("1.0", t("Nessuna criticità con questa gravità.") if filt
                                else t("Nessuna criticità trovata"))

    def _on_select(self, _event=None):
        sel = self.tv.selection()
        if not sel or self._last_report is None:
            return
        try:
            idx = int(sel[0])
            f = self._last_report.findings[idx]
        except Exception:  # noqa: BLE001
            return
        text = (
            f"{t('TITOLO')}: {f.title}\n"
            f"{t('GRAVITÀ')}: {self._severity(f.severity)}   —   {t('FIDUCIA')}: {f.confidence}\n\n"
            f"{t('DESCRIZIONE')}:\n{f.description}\n\n"
            f"FILE: {', '.join(f.files)}\n"
            f"{t('POSIZIONI')}: {'; '.join(f.locations)}\n\n"
            f"{t('EVIDENZA')}: {f.evidence}\n\n"
            f"{t('MOTIVO')}: {f.reason}\n\n"
            f"{t('SUGGERIMENTO')}: {f.suggestion}\n"
        )
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)

    def _on_save(self):
        if self._last_report is None:
            return
        target = filedialog.askdirectory(
            parent=self, title="Esporta report audit in…",
            initialdir=str(self.output_dir_root),
        )
        if not target:
            return
        try:
            paths = self.engine.save_report(self._last_report, Path(target))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Errore", str(exc), parent=self)
            return
        self._unsaved = False
        messagebox.showinfo(
            "Esportato",
            t("Report esportato in:\n{d}", d=target) + "\n\n"
            + "\n".join(p.name for p in paths.values()),
            parent=self,
        )


# =============================================================
# 4) SMART FILL
# =============================================================
def _type_label(name: str, spec: Dict[str, Any]) -> str:
    from .pages.module import TYPE_LABELS
    if spec.get("enum"):
        return t("elenco")
    base = fs.base_type(spec)
    if base == "string" and fs.kind(name, spec) in ("date", "time"):
        return t("data") if fs.kind(name, spec) == "date" else t("ora")
    return t(TYPE_LABELS.get(base, "testo"))


class SmartFillDialog(_ToolWindow):
    def __init__(self, master,
                 smart_fill_engine: SmartFillEngine,
                 rules_manager: RulesManager,
                 module_manager: ModuleManager,
                 output_dir_root: Path):
        super().__init__(master, t("Compilazione smart") + " — DOCX.AI", (1020, 760), (900, 640))
        self.engine = smart_fill_engine
        self.rules_manager = rules_manager
        self.mm = module_manager
        self.output_dir_root = output_dir_root
        self._last_result: Optional[SmartFillResult] = None
        self._loaded_module: Optional[LoadedModule] = None
        self._module_var = tk.StringVar()
        self._folder_var = tk.StringVar()
        self._files_var: List[str] = []
        self._entries: Dict[str, tk.Widget] = {}

        self._build_ui()

    def _build_ui(self):
        _solid_header(self, t("Compilazione smart da documenti"),
                      t("Compila il modulo leggendo informazioni da PDF/DOCX/XLSX/immagini."))

        body = tk.Frame(self, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=12)

        in_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        in_card.pack(fill="x")
        inf = in_card.content

        r1 = tk.Frame(inf, bg=COLORS["card_bg"])
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="Modulo:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=18, anchor="w").pack(side="left")
        self._modules: Dict[str, str] = {}
        try:
            self._modules = _module_choices(self.mm)
        except Exception:  # noqa: BLE001
            pass
        self.mod_combo = ttk.Combobox(r1, values=list(self._modules), textvariable=self._module_var,
                                      state="readonly")
        self.mod_combo.pack(side="left", fill="x", expand=True)
        # scegliere il modulo basta: prima, senza "Carica modulo", si compilava quello precedente
        self.mod_combo.bind("<<ComboboxSelected>>", lambda e: self._on_load_module())

        r2 = tk.Frame(inf, bg=COLORS["card_bg"])
        r2.pack(fill="x", pady=2)
        tk.Label(r2, text="Cartella documenti:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=18, anchor="w").pack(side="left")
        ttk.Entry(r2, textvariable=self._folder_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r2, text="Sfoglia…", style="Secondary.TButton",
                   command=self._pick_folder).pack(side="left")

        r3 = tk.Frame(inf, bg=COLORS["card_bg"])
        r3.pack(fill="x", pady=2)
        tk.Label(r3, text="File aggiuntivi:", font=FONTS["body_bold"],
                 fg=COLORS["text"], bg=COLORS["card_bg"], width=18, anchor="w").pack(side="left")
        self.files_lbl = tk.Label(r3, text="(nessuno)", font=FONTS["body"],
                                  fg=COLORS["muted"], bg=COLORS["card_bg"], anchor="w")
        self.files_lbl.pack(side="left", fill="x", expand=True)
        ttk.Button(r3, text="Scegli file…", style="Secondary.TButton",
                   command=self._pick_files).pack(side="left", padx=(0, 6))
        ttk.Button(r3, text="Pulisci", style="Secondary.TButton",
                   command=self._clear_files).pack(side="left")

        bbar = tk.Frame(inf, bg=COLORS["card_bg"])
        bbar.pack(fill="x", pady=(8, 0))
        ttk.Button(bbar, text="🧠  Compila da documenti",
                   style="Primary.TButton", command=self._on_fill).pack(side="right")

        # Output: fields editor
        out_card = RoundedCard(body, padding=12, bg=COLORS["card_bg"])
        out_card.pack(fill="both", expand=True, pady=(12, 0))
        of = out_card.content
        tk.Label(of, text="Campi modificabili (puoi correggere prima di approvare):",
                 font=FONTS["body_bold"], fg=COLORS["text"], bg=COLORS["card_bg"],
                 anchor="w").pack(fill="x")
        frm_container = tk.Frame(of, bg=COLORS["card_bg"])
        frm_container.pack(fill="both", expand=True, pady=(4, 0))
        self.fields_canvas = tk.Canvas(frm_container, bg=COLORS["card_bg"], height=140,
                                       highlightthickness=0)
        self.fields_sb = ttk.Scrollbar(frm_container, orient="vertical",
                                        command=self.fields_canvas.yview)
        self.fields_canvas.configure(yscrollcommand=self.fields_sb.set)
        self.fields_sb.pack(side="right", fill="y")
        self.fields_canvas.pack(side="left", fill="both", expand=True)
        self.fields_inner = tk.Frame(self.fields_canvas, bg=COLORS["card_bg"])
        self._fields_window = self.fields_canvas.create_window(
            (0, 0), window=self.fields_inner, anchor="nw")
        self.fields_inner.bind(
            "<Configure>",
            lambda e: self.fields_canvas.configure(
                scrollregion=self.fields_canvas.bbox("all")),
        )
        self.fields_canvas.bind(
            "<Configure>", lambda e: self.fields_canvas.itemconfigure(self._fields_window, width=e.width))
        self.bind("<MouseWheel>", self._on_wheel, add="+")

        # Bottom
        bottom = tk.Frame(body, bg=COLORS["bg"])
        bottom.pack(fill="x", side="bottom", pady=(10, 0), before=out_card)
        self.lbl_status = tk.Label(bottom, text="", font=FONTS["body_sm"],
                                   fg=COLORS["muted"], bg=COLORS["bg"], anchor="w")
        self.lbl_status.pack(side="left")
        ttk.Button(bottom, text="Chiudi", style="Secondary.TButton",
                   command=self.request_close).pack(side="right", padx=(8, 0))
        self.btn_save = ttk.Button(bottom, text="💾  Salva dati approvati",
                                   style="Primary.TButton", command=self._on_save,
                                   state="disabled")
        self.btn_save.pack(side="right")
        # Dalla pagina Compila: i dati proseguono nel flusso normale (revisione -> documento
        # compilato DOCX/XLSX/PDF nello Storico). Senza questo si salvava solo un JSON.
        self.on_use: Optional[Callable[[Any, Dict[str, Any], List[str], List[str]], None]] = None
        self.btn_use = ttk.Button(bottom, text="✓  Crea il documento con questi dati",
                                  style="Primary.TButton", command=self._on_use, state="disabled")

    def _on_wheel(self, event: Any) -> None:
        """La rotella scorre l'elenco dei campi (non i testi e gli elenchi, che hanno la loro)."""
        w = event.widget
        if isinstance(w, (tk.Text, ttk.Combobox)) or not str(w).startswith(str(self.fields_canvas)):
            return
        if self.fields_canvas.yview() != (0.0, 1.0):
            self.fields_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _on_use(self) -> None:
        if self._last_result is None or self._loaded_module is None or self.on_use is None:
            return
        data = self._collect_edited_data()
        texts = [d.full_text for d in (self._last_result.documents_used or []) if d.full_text]
        names = [d.path.name for d in (self._last_result.documents_used or [])]
        mod = self._loaded_module
        self.destroy()
        self.on_use(mod, data, texts or names, names)

    # --------------------------------------------------------------
    def preload(self, files, module_slug: Optional[str] = None) -> None:
        """Precompila file e modulo (avvio dalla pagina Compila) e avvia subito la compilazione."""
        self._files_var = [str(f) for f in files]
        self._show_files()
        if module_slug:
            self._module_var.set(next((n for n, s in self._modules.items() if s == module_slug), ""))
            self._on_load_module()
        if self._files_var and self._loaded_module is not None:
            self.after(300, self._on_fill)

    def _on_load_module(self):
        slug = self._modules.get(self._module_var.get(), "")
        if not slug:
            return
        try:
            mod = self.mm.load_module(slug)
            self._loaded_module = mod
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Modulo", str(exc), parent=self)
            return
        self._last_result = None  # i valori trovati erano per l'altro modulo
        self._unsaved = False
        self.btn_save.configure(state="disabled")
        self.btn_use.configure(state="disabled")
        self.lbl_status.configure(text="")
        self._render_fields(mod.schema or {}, {}, {}, [])

    def _pick_folder(self):
        f = filedialog.askdirectory(parent=self, title="Cartella con documenti sorgente")
        if f:
            self._folder_var.set(f)

    def _pick_files(self):
        picked = filedialog.askopenfilenames(
            parent=self, title="File sorgenti",
            filetypes=[("Tutti i formati",
                        "*.pdf *.docx *.xlsx *.txt *.jpg *.jpeg *.png")],
        )
        if picked:
            self._files_var = list(dict.fromkeys(self._files_var + [str(f) for f in picked]))
            self._show_files()

    def _show_files(self) -> None:
        names = [Path(f).name for f in self._files_var]
        text = ", ".join(names[:3]) + (t(" e altri {n}", n=len(names) - 3) if len(names) > 3 else "")
        self.files_lbl.configure(text=text or t("(nessuno)"))

    def _clear_files(self):
        self._files_var = []
        self._show_files()

    # --------------------------------------------------------------
    def _render_fields(self, schema, data, sources: Dict[str, Any],
                       conflicts: List[Any]):
        for w in self.fields_inner.winfo_children():
            w.destroy()
        self._entries = {}
        props = schema.get("properties", {})
        if not props:
            tk.Label(self.fields_inner,
                     text="(nessun campo definito nello schema del modulo)",
                     font=FONTS["body"], fg=COLORS["muted"],
                     bg=COLORS["card_bg"]).pack(anchor="w")
            return
        for key, spec in props.items():
            prop_type = spec.get("type", "string")
            is_array = prop_type == "array"
            is_obj = prop_type == "object"
            row = tk.Frame(self.fields_inner, bg=COLORS["card_bg"])
            row.pack(fill="x", pady=4)
            # Left: label + conflict badge + sources
            left = tk.Frame(row, bg=COLORS["card_bg"])
            left.pack(side="left", fill="both", expand=True)
            title_row = tk.Frame(left, bg=COLORS["card_bg"])
            title_row.pack(fill="x")
            lbl = tk.Label(title_row, text=spec.get("title") or key.replace("_", " ").capitalize(), font=FONTS["body_bold"],
                           fg=COLORS["text"], bg=COLORS["card_bg"], anchor="w")
            lbl.pack(side="left")
            tk.Label(title_row, text="  " + _type_label(key, spec),
                     font=FONTS["body_sm"], fg=COLORS["muted"],
                     bg=COLORS["card_bg"], anchor="w").pack(side="left")
            # Conflict badge
            has_conflict = any(c.field == key for c in conflicts)
            if has_conflict:
                tk.Label(title_row, text="  ⚠ CONFLITTO  ",
                         background="#dc3545", foreground="white",
                         font=FONTS["body_sm_bold"]).pack(side="left", padx=6)
            desc = spec.get("description")
            if desc:
                tk.Label(left, text=shown_hint(desc), font=FONTS["body_sm"],
                         fg=COLORS["muted"], bg=COLORS["card_bg"],
                         anchor="w", justify="left", wraplength=700).pack(fill="x")
            # Source
            field_src = sources.get(key)
            if field_src:
                txt_srcs = []
                for s in (field_src.sources if hasattr(field_src, "sources") else []):
                    if isinstance(s, SourceRef):
                        txt_srcs.append(s.to_display())
                if txt_srcs:
                    src_lbl = tk.Label(left,
                        text=t("Fonte: ") + " | ".join(txt_srcs[:3]),
                        font=FONTS["body_sm"], fg=col("success"), bg=col("success_soft"),
                        anchor="w", justify="left", wraplength=700, padx=6, pady=2)
                    src_lbl.pack(fill="x", pady=(2, 0))
            if has_conflict:
                for c in conflicts:
                    if c.field == key:
                        alts = "  /  ".join(str(v) for v in c.values())
                        tk.Label(left,
                            text=t("Valori diversi nei documenti: {v}", v=alts),
                            font=FONTS["body_sm"], fg=col("danger"), bg=col("danger_soft"),
                            anchor="w", justify="left", wraplength=700,
                            padx=6, pady=2).pack(fill="x", pady=(2, 0))
            # Right: editor entry
            right = tk.Frame(row, bg=COLORS["card_bg"])
            right.pack(side="right", padx=(10, 0))
            val = data.get(key)
            if isinstance(val, str) and val.strip() in ("[DA COMPILARE]", "NON_SPECIFICATO"):
                val = None  # segnaposto interni: il campo resta vuoto
            if is_array or is_obj:
                txt = tk.Text(right, height=3, width=52,
                              **ModernTheme.text_widget_kwargs(multiline=True))
                txt.pack()
                if val not in (None, "", [], {}):
                    from .dialogs.review import ReviewDialog
                    txt.insert("1.0", ReviewDialog._array_to_text(val) if isinstance(val, list) else
                               json.dumps(val, ensure_ascii=False) if isinstance(val, dict) else str(val))
                self._entries[key] = txt
                continue
            var = tk.StringVar()
            choices = self._choices(spec)
            if choices is None:
                ttk.Entry(right, textvariable=var, width=52).pack()
            else:
                ttk.Combobox(right, textvariable=var, width=50, values=[""] + choices, state="readonly").pack()
            if isinstance(val, bool):
                var.set(t("Sì") if val else t("No"))
            elif spec.get("enum"):
                var.set(enum_label(val))
            elif val not in (None, ""):
                var.set(shown_day(val) if isinstance(val, str) else
                        format_number(val, decimal="." if current_language() == "en-US" else ","))
            self._entries[key] = var

    @staticmethod
    def _choices(spec: Dict[str, Any]) -> Optional[List[str]]:
        if spec.get("enum"):
            return [enum_label(v) for v in spec["enum"]]
        return [t("Sì"), t("No")] if fs.base_type(spec) == "boolean" else None

    def _collect_edited_data(self) -> Dict[str, Any]:
        """Valori della finestra con il tipo giusto (numeri e sì/no erano salvati come testo)."""
        from .dialogs.review import ReviewDialog
        out: Dict[str, Any] = {}
        if self._loaded_module is None:
            return out
        props = (self._loaded_module.schema or {}).get("properties", {})
        for k, w in self._entries.items():
            spec = props.get(k) or {}
            kind = fs.base_type(spec)
            raw = (w.get() if isinstance(w, tk.StringVar) else w.get("1.0", "end-1c")).strip()
            if kind == "array":
                out[k] = ReviewDialog._text_to_array(raw, spec)
            elif kind == "object":
                try:
                    out[k] = json.loads(raw) if raw else {}
                except ValueError:
                    out[k] = raw
            elif kind == "boolean":
                out[k] = {t("Sì"): True, t("No"): False}.get(raw)
            elif kind in ("number", "integer"):
                num = parse_number(raw, decimal="." if current_language() == "en-US" else ",")
                out[k] = (int(num) if num == int(num) else num) if num is not None else raw or None
            elif spec.get("enum"):
                out[k] = {enum_label(v): v for v in spec["enum"]}.get(raw, raw)
            else:
                out[k] = stored_day(raw)
        return out

    # --------------------------------------------------------------
    def _on_fill(self):
        if self._loaded_module is None:
            messagebox.showwarning("Modulo", "Prima seleziona un modulo.",
                                   parent=self)
            return
        folder = self._folder_var.get().strip()
        if not folder and not self._files_var:
            if not messagebox.askyesno("Nessun documento",
                "Nessuna cartella/file selezionato. Vuoi procedere lo stesso?", parent=self):
                return
        if folder and not Path(folder).is_dir():
            messagebox.showerror("Cartella mancante", t("Cartella non trovata:\n{f}", f=folder), parent=self)
            return
        module = self._loaded_module
        folder_p = Path(folder) if folder else None
        files_p = [Path(p) for p in self._files_var]
        def _worker(progress_cb=None):
            return self.engine.fill_from_documents(
                module=module,
                reference_folder=folder_p,
                reference_files=files_p or None,
                progress_cb=progress_cb or (lambda m: None),
            )
        def _done(res, err):
            if err:
                self._failed("Errore compilazione", err)
                return
            self._unsaved = True
            r: SmartFillResult = res
            self._last_result = r
            self._render_fields(module.schema or {}, r.data, r.fields_with_sources,
                                r.conflicts)
            msg = r.summary
            if r.validation_errors:
                msg += " — " + t("campi da controllare: {n}", n=len(r.validation_errors))
            self.lbl_status.configure(text="✓  " + msg)
            self.btn_save.configure(state="normal")
            if self.on_use is not None:
                self.btn_use.pack(side="right", padx=(0, 8))
                self.btn_use.configure(state="normal")
        self._start(t("Compilazione smart in corso…"))
        _BackgroundWorker(self, t("Compilazione smart"),
                          t("Analisi documenti e campi del modulo…"),
                          target=_worker, on_done=_done)

    def _on_save(self):
        if self._last_result is None or self._loaded_module is None:
            return
        target = filedialog.askdirectory(
            parent=self, title="Salva dati approvati in…",
            initialdir=str(self.output_dir_root),
        )
        if not target:
            return
        edited = self._collect_edited_data()
        try:
            paths = self.engine.save_approved(
                module=self._loaded_module, result=self._last_result,
                output_dir=Path(target), approved_data=edited,
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Errore", str(exc), parent=self)
            return
        self._unsaved = False
        messagebox.showinfo("Salvato",
            t("Dati approvati salvati in:\n{d}", d=target) + "\n\n"
            + "\n".join(p.name for p in paths.values()), parent=self)
