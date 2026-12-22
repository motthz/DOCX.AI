"""Creazione di un nuovo modulo: da template DOCX/XLSX oppure vuoto."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Any, Optional

import customtkinter as ctk

from ...security import safe_slug
from ..design import C, font
from ..i18n import t
from ..icons import icon
from ..widgets import FitScroll, button, label
from .base import Dialog


# suggerimenti: il campo e' libero, l'AI usa il testo come contesto
DOC_TYPES = ["Rapporto di intervento", "Verbale di riunione", "Richiesta d'acquisto", "Offerta commerciale",
             "Checklist di controllo", "Modulo di consegna", "Scheda cliente", "Nota spese",
             "Relazione tecnica", "Modulo HR", "Non conformità", "Certificato"]


class NewModuleDialog(Dialog):
    def __init__(self, win: Any, initial_file: Optional[Path] = None):
        super().__init__(win.root, t("Nuovo modulo"), width=760, height=760, icon_name="file-plus",
                         subtitle=t("Un modulo è il modello di un documento (rapporto, verbale, scheda, richiesta…): l'AI ne "
                                    "compila i campi partendo dalle informazioni che fornisci."))
        self.win = win
        self.template: Optional[Path] = None
        self.mode = ctk.StringVar(value="template")

        body = FitScroll(self.body)  # schermi bassi o testo ingrandito: si scorre invece di tagliare
        body.pack(fill="both", expand=True)
        label(body, t("Come vuoi crearlo?"), kind="h4").pack(anchor="w")
        modes = ctk.CTkFrame(body, fg_color="transparent")
        modes.pack(fill="x", pady=(4, 10))
        modes.columnconfigure((0, 1), weight=1, uniform="m")
        self._cards = {}
        for col, (key, ic, title, desc) in enumerate((
                ("template", "layout-template", t("Da un mio file (DOCX/XLSX)"),
                 t("Usa un tuo documento Word o Excel: poi trascini i campi nei punti da compilare.")),
                ("empty", "file-plus", t("Modulo vuoto"),
                 t("Parti da zero con uno schema minimo; potrai aggiungere template e campi dopo.")))):
            card = ctk.CTkFrame(modes, fg_color=C["surface"], border_width=2, border_color=C["border"],
                                corner_radius=12, cursor="hand2")
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 6 if col == 0 else 0))
            ctk.CTkLabel(card, text="", image=icon(ic, 24, "primary")).pack(anchor="w", padx=14, pady=(10, 2))
            ctk.CTkLabel(card, text=title, font=font("body_b"), text_color=C["text"], anchor="w").pack(
                fill="x", padx=14)
            ctk.CTkLabel(card, text=desc, font=font("small"), text_color=C["text_muted"], anchor="w",
                         justify="left", wraplength=300).pack(fill="x", padx=14, pady=(0, 10))
            for w in [card, *card.winfo_children()]:
                w.bind("<Button-1>", lambda e, k=key: self._choose(k), add="+")
            self._cards[key] = card

        form = ctk.CTkFrame(body, fg_color="transparent")
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        from ..dnd import FileDropZone
        self.file_row = FileDropZone(form, t("Trascina qui il tuo file Word o Excel"),
                                     t("oppure sceglilo dal computer"), t("Scegli file…"), self._dropped,
                                     self._pick, icon_name="upload", height=118)
        self.file_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        if not self.file_row.drop_enabled:
            self.file_row.title.configure(text=t("Scegli il tuo file Word o Excel"))
            self.file_row.hint.configure(text=t("Nessun file selezionato"))
        self.file_lbl = self.file_row.hint

        label(form, t("Nome *"), kind="body_b").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=6)
        self.name = ctk.CTkEntry(form, height=34, placeholder_text=t("es. Verbale di riunione, Richiesta d'acquisto, Rapporto intervento"))
        self.name.grid(row=1, column=1, sticky="ew", pady=6)
        label(form, t("Descrizione"), kind="body_b").grid(row=2, column=0, sticky="nw", padx=(0, 12), pady=6)
        self.desc = ctk.CTkTextbox(form, height=50, border_width=1, border_color=C["border"])
        self.desc.grid(row=2, column=1, sticky="ew", pady=6)
        label(form, t("Tipo di documento"), kind="body_b").grid(row=4, column=0, sticky="w", padx=(0, 12), pady=6)
        self.doc_type = ctk.CTkComboBox(form, height=34, values=[t(d) for d in DOC_TYPES])
        self.doc_type.set("")
        self.doc_type.grid(row=4, column=1, sticky="ew", pady=6)
        label(form, t("Codice (opzionale)"), kind="body_b").grid(row=3, column=0, sticky="w", padx=(0, 12), pady=6)
        self.slug = ctk.CTkEntry(form, height=34, placeholder_text=t("generato dal nome se vuoto"))
        self.slug.grid(row=3, column=1, sticky="ew", pady=6)

        self.create_btn = button(self.footer, t("Crea modulo"), self._create, kind="primary", icon_name="check")
        self.create_btn.pack(side="right", padx=(8, 20), pady=12)
        button(self.footer, t("Annulla"), self.cancel).pack(side="right", pady=12)
        # Invio crea il modulo, ma non mentre si va a capo nella descrizione
        self.bind("<Return>", lambda e: None if isinstance(e.widget, tk.Text) else self._create())
        self._choose("template")
        if initial_file is not None:
            self._set_file(Path(initial_file))
        self.after(200, self.name.focus_set)

    def _choose(self, key: str) -> None:
        self.mode.set(key)
        for k, card in self._cards.items():
            card.configure(border_color=C["primary"] if k == key else C["border"],
                           fg_color=C["primary_soft"] if k == key else C["surface"])
        if key == "template":
            self.file_row.grid()
        else:
            self.file_row.grid_remove()

    def _pick(self) -> None:
        f = filedialog.askopenfilename(parent=self, title=t("Scegli il template"),
                                       filetypes=[(t("Template DOCX/XLSX"), "*.docx *.xlsx")])
        if f:
            self._set_file(Path(f))

    def _dropped(self, files) -> None:
        ok = [f for f in files if f.suffix.lower() in (".docx", ".xlsx")]
        if not ok:
            self.win.toast(t("Trascina un file Word (.docx) o Excel (.xlsx)."), "warning")
            return
        self._set_file(ok[0])

    def _set_file(self, path: Path) -> None:
        self.template = path
        self._choose("template")
        self.file_row.title.configure(text="✓ " + self.template.name)
        self.file_lbl.configure(text=t("Puoi trascinare un altro file per cambiarlo"))
        self.file_row.highlight(True)
        if not self.name.get().strip():
            base = name = self.template.stem.replace("_", " ").strip().capitalize()
            n = 2
            while safe_slug(name).lower() in self._taken():  # secondo modulo dallo stesso file
                name = f"{base} ({n})"
                n += 1
            self.name.insert(0, name)

    def _taken(self) -> set:
        """Nomi gia' usati: cartelle dei moduli (anche archiviati) e nomi mostrati nell'elenco."""
        ws = self.win.mm.workspace
        folders = {p.name.lower() for p in ws.iterdir()} if ws.is_dir() else set()
        return folders | {safe_slug(m.name).lower() for m in self.win.modules}

    def _create(self) -> None:
        name = self.name.get().strip()
        if not name:
            self.win.toast(t("Inserisci un nome per il modulo."), "warning")
            self.name.focus_set()
            return
        if self.mode.get() == "template" and self.template is None:
            self.win.toast(t("Scegli un file DOCX o XLSX come template."), "warning")
            return
        slug = self.slug.get().strip() or None
        desc = self.desc.get("1.0", "end").strip() or None
        if safe_slug(slug or name).lower() in self._taken():
            self.win.toast(t("Esiste già un modulo con questo nome (forse archiviato): scegline un altro."), "warning")
            self.name.focus_set()
            return
        self.create_btn.configure(state="disabled")
        try:
            if self.mode.get() == "template":
                mod = self.win.mm.create_module_from_template(
                    name=name, template_file=self.template, slug=slug, description=desc, allow_empty=True)
            else:
                mod = self.win.mm.create_module(name=name, template_type="docx", slug=slug, description=desc)
        except Exception as exc:  # noqa: BLE001
            self.create_btn.configure(state="normal")
            self.win.toast(t("Creazione non riuscita: {e}", e=exc), "error")
            return
        if self.doc_type.get().strip():
            mod = self.win.mm.set_document_type(mod.slug, self.doc_type.get())
        try:
            self.win.app.rules_manager.ensure_module_rules_exist(mod.folder_path)
        except Exception:  # noqa: BLE001
            pass
        invalid = list(getattr(self.win.mm, "last_invalid_placeholders", []) or [])             if self.mode.get() == "template" else []
        from_file = self.mode.get() == "template"
        self.close()
        self.win.refresh_modules(quiet=True)
        self.win.select_module(mod.slug)
        self.win.show_page("module")
        if from_file and not (mod.schema or {}).get("properties"):
            # file senza campi {{...}}: si passa subito a trascinarli nel documento
            from .template_editor import open_visual_editor
            self.win.root.after(300, lambda: open_visual_editor(self.win, mod, first_time=True))
        else:
            self.win.toast(t("Modulo creato: {name}", name=mod.name), "success",
                           action=(t("Modifica i campi"), lambda: self._edit(mod)))
        if invalid:
            from tkinter import messagebox
            messagebox.showwarning(
                t("Segnaposto non riconosciuti"),
                t("Questi segnaposto del template non sono validi e resteranno così nel documento:\n\n{items}\n\n"
                  "Il nome di un campo può contenere solo lettere, numeri e _ (niente spazi o trattini), "
                  "es. {example}. Correggi il template e ricrea il modulo, oppure usa l'editor visuale.",
                  items="\n".join(invalid[:15]), example="{{nome_cliente}}"), parent=self.win.root)

    def _edit(self, mod) -> None:
        from .template_editor import open_visual_editor
        open_visual_editor(self.win, self.win.mm.load_module(mod.slug))
