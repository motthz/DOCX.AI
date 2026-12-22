"""JSON schema editor dialog: Treeview guided for Draft-07-ish simple schemas.

Creates/edits a module's schema.json with fields: Field / Type / Required? / Description.
Supports add string / number / integer / boolean / enum / array<string> / object (empty stub).
Before saving, prevalidates via jsonschema Draft7Validator.check_schema.
"""

from __future__ import annotations

import copy
import re
import tkinter as tk
from tkinter import messagebox
from typing import Any, Dict, List, Optional

try:
    from tkinter import ttk
except Exception:  # noqa: BLE001
    ttk = None  # type: ignore

from ..numformat import enum_label
from .i18n import shown_hint, t
from .theme import COLORS, apply_theme, center_window, dialog_keys, px

ALLOWED_TYPES = ("string", "integer", "number", "boolean", "array<string>", "enum")


# come si leggono nella finestra (i nomi interni restano solo nello schema)
TYPE_LABELS = {"string": "Testo", "integer": "Numero intero", "number": "Numero con decimali", "boolean": "Sì / No",
               "enum": "Scelta da elenco", "array<string>": "Elenco", "array<object>": "Elenco a colonne",
               "string (data)": "Data"}


class FieldForm:
    """Nome, descrizione, valori e obbligatorieta' di un campo in un'unica finestra."""

    def __init__(self, editor: "SchemaEditorDialog", title: str, name: str, spec: Dict[str, Any],
                 required: bool, *, iid: str = ""):
        self.editor, self.spec, self.iid = editor, spec, iid
        self.name, self.required, self.ok = name, required, False
        self.top = tk.Toplevel(editor.top)
        self.top.withdraw()
        self.top.title(title)
        self.top.configure(bg=COLORS["white"])
        self.top.transient(editor.top)
        self.top.resizable(False, False)
        box = ttk.Frame(self.top, padding=16)
        box.pack(fill="both", expand=True)
        self._name = self._entry(box, t("Nome del campo"), name, t("Lettere, numeri e _ (gli spazi diventano _)."))
        self._desc = self._entry(box, t("Descrizione per l'AI"), str(spec.get("description", "") or ""),
                                 t("Cosa deve scrivere l'AI in questo campo."))
        self._values: Optional[ttk.Entry] = None
        if isinstance(spec.get("enum"), list):
            self._values = self._entry(box, t("Valori ammessi"), ", ".join(str(v) for v in spec["enum"]),
                                       t("Separati da virgola, ad esempio: Sì, No, Non specificato"))
        self._req = tk.BooleanVar(self.top, value=required)
        ttk.Checkbutton(box, text="Campo obbligatorio", variable=self._req).pack(anchor="w", pady=(2, 14))
        end = ttk.Frame(box)
        end.pack(fill="x")
        ttk.Button(end, text="OK", style="Primary.TButton", command=self._accept).pack(side="right")
        ttk.Button(end, text="Annulla", command=self.top.destroy).pack(side="right", padx=8)
        self.top.bind("<Return>", lambda e: self._accept())
        dialog_keys(self.top, self.top.destroy)
        center_window(self.top)
        self.top.deiconify()

    @staticmethod
    def _entry(box: ttk.Frame, title: str, value: str, hint: str) -> ttk.Entry:
        ttk.Label(box, text=title, style="Title.H4.TLabel").pack(anchor="w")
        entry = ttk.Entry(box, width=54)
        entry.insert(0, value)
        entry.pack(fill="x", pady=(4, 2))
        ttk.Label(box, text=hint, style="Subtle.TLabel").pack(anchor="w", pady=(0, 10))
        return entry

    def _accept(self) -> None:
        name = "_".join(self._name.get().split())  # "data consegna" -> "data_consegna"
        if not re.fullmatch(r"[^\W\d]\w*", name):
            messagebox.showwarning("Attenzione", "Scrivi un nome che inizi con una lettera e contenga solo "
                                   "lettere, numeri e _.", parent=self.top)
            self._name.focus_set()
            return
        if self.editor._taken(name, self.iid):
            messagebox.showwarning("Attenzione", t("Campo '{n}' già esistente.", n=name), parent=self.top)
            self._name.focus_set()
            return
        if self._values is not None:
            old = {str(v): v for v in self.spec["enum"]}  # numeri e null restano del loro tipo
            values = [old.get(v.strip(), v.strip()) for v in self._values.get().split(",") if v.strip()]
            if not values:
                messagebox.showwarning("Attenzione", "Scrivi almeno un valore ammesso.", parent=self.top)
                self._values.focus_set()
                return
            self.spec["enum"] = list(dict.fromkeys(values))
        if self._desc.get().strip():
            self.spec["description"] = self._desc.get().strip()
        else:
            self.spec.pop("description", None)
        self.name, self.required, self.ok = name, bool(self._req.get()), True
        self.top.destroy()

    def run(self) -> bool:
        self.top.wait_visibility()
        self.top.grab_set()
        self._name.focus_set()
        self._name.select_range(0, "end")
        self.top.wait_window()
        try:
            self.editor.top.grab_set()
            self.editor._tv.focus_set()
        except tk.TclError:
            pass
        return self.ok


class SchemaEditorDialog:
    """Modal dialog. Call `.run()` returns (accepted: bool, new_schema_dict)."""

    def __init__(self, master, schema: Dict[str, Any], *, title: str = "Modifica schema JSON",
                 initial_descriptions: Optional[Dict[str, str]] = None):
        self.result = False
        self.new_schema: Dict[str, Any] = {}
        self._schema = dict(schema or {})
        self._descriptions = dict(initial_descriptions or {})
        self.top = tk.Toplevel(master)
        self.top.title(title)
        apply_theme(self.top)
        self.top.configure(bg=COLORS["white"])
        center_window(self.top, 980, 580)
        self.top.minsize(min(px(self.top, 820), self.top.winfo_width()), min(px(self.top, 400), self.top.winfo_height()))
        self.top.transient(master)
        self._build()
        self._initial = self._collect_schema()
        dialog_keys(self.top, self._on_cancel)
        self.top.wait_visibility()
        self.top.grab_set()

    # --------------------------------------------------------------
    def _build(self) -> None:
        pad = {"padx": 10, "pady": 6}
        ttk.Label(self.top, text="Campi del modulo — doppio clic su una riga per modificarla:",
                  style="Title.H4.TLabel").pack(anchor="w", **pad)
        # i pulsanti prima della tabella: su una riga sola in fondo "Annulla" restava fuori
        end = ttk.Frame(self.top)
        end.pack(side="bottom", fill="x", padx=10, pady=(4, 12))
        ttk.Button(end, text="Modifica campo", command=self._edit_selected).pack(side="left", padx=(0, 8))
        ttk.Button(end, text="Elimina campo", command=self._delete_selected).pack(side="left")
        ttk.Button(end, text="Salva", style="Primary.TButton", command=self._on_save).pack(side="right")
        ttk.Button(end, text="Annulla", command=self._on_cancel).pack(side="right", padx=8)
        add = ttk.Frame(self.top)
        add.pack(side="bottom", fill="x", padx=10, pady=(0, 4))
        ttk.Label(add, text="Aggiungi:").pack(side="left", padx=(0, 6))
        for typ in ("string", "string (data)", *ALLOWED_TYPES[1:]):
            ttk.Button(add, text=TYPE_LABELS[typ], command=lambda k=typ: self._add_row(k)).pack(
                side="left", padx=(0, 6))
        frame = ttk.Frame(self.top)
        frame.pack(fill="both", expand=True, **pad)
        cols = ("field", "type", "required", "description")
        tv = ttk.Treeview(frame, columns=cols, show="headings")
        for c, label, w in (("field", t("Campo"), 260), ("type", t("Tipo"), 150),
                            ("required", t("Obbl."), 60), ("description", t("Descrizione"), 420)):
            tv.heading(c, text=label, anchor="w")
            tv.column(c, width=px(self.top, w), anchor="w")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self._tv = tv
        tv.bind("<Double-1>", self._on_double)
        tv.bind("<Return>", lambda e: self._edit_selected())
        tv.bind("<Delete>", lambda e: self._delete_selected())

        self._load_from_schema()

    @staticmethod
    def _type_str(spec: Dict[str, Any]) -> str:
        if isinstance(spec.get("enum"), list):
            return "enum"
        typ = spec.get("type", "string")
        if isinstance(typ, list):
            typ = next((x for x in typ if x != "null"), "string")
        if typ == "array":
            # elenco di righe con piu' colonne (azioni: attivita/responsabile/scadenza)
            items = spec.get("items") if isinstance(spec.get("items"), dict) else {}
            return "array<object>" if items.get("type") == "object" else "array<string>"
        if typ == "string" and spec.get("format") in ("date", "date-time"):
            return "string (data)"
        return typ if typ in ALLOWED_TYPES else "string"

    def _row_values(self, name: str, spec: Dict[str, Any], required: bool) -> tuple:
        desc = shown_hint(spec.get("description", self._descriptions.get(name, "")))
        if isinstance(spec.get("enum"), list):
            desc = (desc + "  " if desc else "") + "[" + ", ".join(enum_label(v) for v in spec["enum"]) + "]"
        return (name, t(TYPE_LABELS[self._type_str(spec)]), "✓" if required else "", desc)

    def _load_from_schema(self) -> None:
        # Ogni riga conserva la definizione completa del campo (formato data, valori
        # dell'elenco, titolo...): salvare senza modifiche non deve perdere nulla.
        props = (self._schema or {}).get("properties", {}) or {}
        req = set((self._schema or {}).get("required", []) or [])
        self._specs: Dict[str, Dict[str, Any]] = {}
        self._orig_names: Dict[str, str] = {}
        for field, spec in props.items():
            spec = copy.deepcopy(spec if isinstance(spec, dict) else {})
            iid = self._tv.insert("", "end", values=self._row_values(field, spec, field in req))
            self._specs[iid] = spec
            self._orig_names[iid] = field

    def _taken(self, name: str, iid: str = "") -> bool:
        return any(self._tv.set(r, "field") == name for r in self._tv.get_children("") if r != iid)

    def _add_row(self, type_str: str) -> None:
        if type_str == "enum":
            spec: Dict[str, Any] = {"type": "string", "enum": []}
        elif type_str == "array<string>":
            spec = {"type": "array", "items": {"type": "string"}}
        elif type_str == "string (data)":
            spec = {"type": "string", "format": "date"}
        else:
            spec = {"type": type_str}
        form = FieldForm(self, t("Nuovo campo · {type}", type=t(TYPE_LABELS[type_str])), "", spec, False)
        if not form.run():
            return
        iid = self._tv.insert("", "end", values=self._row_values(form.name, spec, form.required))
        self._specs[iid] = spec
        self._tv.selection_set(iid)
        self._tv.see(iid)

    def _edit_selected(self) -> None:
        if self._tv.selection():
            self._on_double()
        else:
            messagebox.showinfo("Attenzione", "Seleziona prima un campo dall'elenco.", parent=self.top)

    def _delete_selected(self) -> None:
        if not self._tv.selection():
            messagebox.showinfo("Attenzione", "Seleziona prima un campo dall'elenco.", parent=self.top)
            return
        for iid in self._tv.selection():
            self._tv.delete(iid)
            self._specs.pop(iid, None)

    def _on_double(self, _evt=None) -> None:
        iid = self._tv.identify_row(_evt.y) if _evt is not None else next(iter(self._tv.selection()), "")
        if not iid:  # doppio clic sull'intestazione o nello spazio vuoto
            return
        field = str(self._tv.item(iid, "values")[0])
        spec = self._specs.setdefault(iid, {"type": "string"})
        form = FieldForm(self, t("Modifica campo · {type}", type=t(TYPE_LABELS[self._type_str(spec)])), field, spec,
                         bool(self._tv.set(iid, "required")), iid=iid)
        if not form.run():
            return
        old = self._orig_names.get(iid)
        if old and form.name != old:
            messagebox.showinfo("Campo rinominato",
                                t("Ricorda di rinominare anche il segnaposto {a} in {b} nel template, altrimenti "
                                  "il campo non verrà compilato.", a="{{" + old + "}}", b="{{" + form.name + "}}"),
                                parent=self.top)
        self._tv.item(iid, values=self._row_values(form.name, spec, form.required))

    # --------------------------------------------------------------
    def _collect_schema(self) -> Dict[str, Any]:
        properties: Dict[str, Any] = {}
        required: List[str] = []
        for iid in self._tv.get_children(""):
            field, _type_str, req, _desc = self._tv.item(iid, "values")
            field = str(field).strip()
            if not field:
                continue
            properties[field] = copy.deepcopy(self._specs.get(iid) or {"type": "string"})
            if "✓" in str(req):
                required.append(field)
        out: Dict[str, Any] = dict(self._schema or {})  # conserva $schema, title e altre chiavi
        out.setdefault("$schema", "https://json-schema.org/draft/2020-12/schema")
        out.setdefault("title", "Modulo")
        out.update({"type": "object", "additionalProperties": False, "properties": properties,
                    "required": required})
        return out

    def _on_save(self) -> None:
        sch = self._collect_schema()
        try:
            import jsonschema
            try:
                jsonschema.Draft7Validator.check_schema(sch)
            except Exception:  # noqa: BLE001
                try:
                    jsonschema.validators.validator_for(sch).check_schema(sch)
                except Exception as ve2:  # noqa: BLE001
                    raise ve2
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Schema non valido",
                                    t("Lo schema prodotto non è valido:\n{e}", e=exc),
                                    parent=self.top)
            return
        self.new_schema = sch
        self.result = True
        self.top.destroy()

    def _on_cancel(self) -> None:
        if self._collect_schema() != self._initial and not messagebox.askyesno(
                "Modifiche non salvate", "Chiudere senza salvare le modifiche ai campi?", parent=self.top):
            return
        self.result = False
        self.new_schema = {}
        self.top.destroy()

    def run(self) -> tuple:
        self.top.wait_window()
        return (self.result, self.new_schema)
