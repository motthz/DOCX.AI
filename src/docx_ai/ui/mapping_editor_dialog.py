"""Mapping editor dialog for XLSX templates.

Shows the mapping as a Treeview (Field / Type / Sheet / Cell) and a small
XLSX sheet/cell preview. Double-click a cell in the sheet preview to assign
it to the currently selected mapping row.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import Any, Dict, Optional

try:
    from tkinter import ttk
except Exception:  # noqa: BLE001
    ttk = None  # type: ignore
from tkinter import messagebox

from .i18n import t
from .theme import COLORS, apply_theme, center_window, dialog_keys, px


TYPE_LABELS = {"cell": "Cella", "joined_cell": "Elenco unito"}


def _type_label(kind: str) -> str:
    return t(TYPE_LABELS[kind]) if kind in TYPE_LABELS else kind


class MappingEditorDialog:
    """Modal dialog. Call run() → (accepted: bool, new_mapping_dict)."""

    def __init__(self, master, template_path: Path, mapping: Dict[str, Any],
                 schema: Optional[Dict[str, Any]] = None,
                 title: str = "Mappatura celle Excel"):
        self.template_path = Path(template_path)
        self.result = False
        self.new_mapping: Dict[str, Any] = {}
        self._mapping = {k: dict(v) if isinstance(v, dict) else v for k, v in (mapping or {}).items()}
        self._schema = schema or {}
        self.top = tk.Toplevel(master)
        self.top.title(title)
        apply_theme(self.top)
        self.top.configure(bg=COLORS["white"])
        center_window(self.top, 1080, 640)
        self.top.minsize(min(px(self.top, 860), self.top.winfo_width()), min(px(self.top, 460), self.top.winfo_height()))
        self.top.transient(master)
        self._build()
        self._initial = self._rows()
        dialog_keys(self.top, self._on_cancel)
        self.top.wait_visibility()
        self.top.grab_set()

    def _build(self) -> None:
        # i pulsanti per primi: impacchettati dopo i due riquadri restavano schiacciati tra loro
        bb = ttk.Frame(self.top)
        bb.pack(side="bottom", fill="x", padx=10, pady=8)
        ttk.Button(bb, text="Aggiungi campi mancanti", command=self._auto_from_schema).pack(side="left", padx=4)
        ttk.Button(bb, text="Elimina selezionati", command=self._delete_selected).pack(side="left", padx=4)
        ttk.Button(bb, text="Salva", style="Primary.TButton", command=self._on_save).pack(side="right", padx=4)
        ttk.Button(bb, text="Annulla", command=self._on_cancel).pack(side="right", padx=4)
        # Left: mapping treeview
        pad = {"padx": 10, "pady": 6}
        left = ttk.LabelFrame(self.top, text="Mappatura campi → celle")
        left.pack(side="left", fill="both", expand=True, **pad)
        cols = ("field", "type", "sheet", "cell", "sep")
        tv = ttk.Treeview(left, columns=cols, show="headings")
        for c, label, w in (("field", t("Campo"), 160), ("type", t("Tipo"), 90),
                            ("sheet", t("Foglio"), 120), ("cell", t("Cella"), 90),
                            ("sep", t("Separatore"), 90)):
            tv.heading(c, text=label, anchor="w")
            tv.column(c, width=px(self.top, w), anchor="w")
        if not any(isinstance(v, dict) and v.get("type") == "joined_cell" for v in self._mapping.values()):
            tv.configure(displaycolumns=cols[:-1])  # il separatore serve solo alle celle unite
        vsb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        vsb.pack(side="right", fill="y", pady=8)
        self._tv = tv

        # Right: XLSX preview
        right = ttk.LabelFrame(self.top, text=t("Template: {f}",
                                                    f=self.template_path.name))
        right.pack(side="right", fill="both", expand=True, **pad)
        top_row = ttk.Frame(right)
        top_row.pack(fill="x", padx=8, pady=(6, 4))
        ttk.Label(top_row, text="Foglio:").pack(side="left")
        self._sheet_var = tk.StringVar()
        self._sheet_cb = ttk.Combobox(top_row, textvariable=self._sheet_var, state="readonly", width=30)
        self._sheet_cb.pack(side="left", padx=6)
        hint = ttk.Label(right, text="Scegli un campo a sinistra, poi doppio clic sulla sua cella qui sotto.",
                         style="Subtle.TLabel", justify="left")
        hint.pack(fill="x", padx=8, pady=(0, 6))
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=max(120, e.width - 4)))
        self._sheet_cb.bind("<<ComboboxSelected>>", self._reload_sheet)
        grid = ttk.Frame(right)
        grid.pack(fill="both", expand=True)
        tv2 = ttk.Treeview(grid, show="headings", height=22)
        sb = ttk.Scrollbar(grid, orient="vertical", command=tv2.yview)
        hsb = ttk.Scrollbar(grid, orient="horizontal", command=tv2.xview)
        tv2.configure(yscrollcommand=sb.set, xscrollcommand=hsb.set)
        self._preview_tv = tv2
        self._preview_tv.bind("<Double-1>", self._on_cell_dblclick)
        tv2.grid(row=1, column=0, sticky="nsew", padx=(8, 0), pady=(0, 8))
        sb.grid(row=1, column=1, sticky="ns", pady=(0, 8))
        hsb.grid(row=2, column=0, columnspan=2, sticky="ew", padx=(8, 0))
        grid.rowconfigure(1, weight=1)
        grid.columnconfigure(0, weight=1)

        self._load_mapping_rows()
        self._load_workbook()

    # --------------------------------------------------------------
    def _auto_from_schema(self) -> None:
        props = (self._schema or {}).get("properties", {}) or {}
        existing = set(self._tv.set(r, "field") for r in self._tv.get_children(""))
        for k in props.keys():
            if k not in existing:
                self._tv.insert("", "end", values=(k, _type_label("cell"), "", "", ""))

    def _delete_selected(self) -> None:
        for iid in self._tv.selection():
            self._tv.delete(iid)

    def _load_mapping_rows(self) -> None:
        for r in self._tv.get_children(""):
            self._tv.delete(r)
        for field, spec in self._mapping.items():
            if not isinstance(spec, dict):
                continue
            typ = str(spec.get("type", "cell"))
            sheet = str(spec.get("sheet", ""))
            cell = str(spec.get("cell", ""))
            sep = str(spec.get("separator", "")) if typ == "joined_cell" else ""
            sep = t("a capo") if sep == "\n" else sep
            self._tv.insert("", "end", values=(field, _type_label(typ), sheet, cell, sep))

    # --------------------------------------------------------------
    def _load_workbook(self) -> None:
        try:
            from ..parsers.xlsx_parser import load_workbook_safe
            wb = load_workbook_safe(self.template_path)
        except Exception as exc:  # noqa: BLE001
            self._wb = None
            messagebox.showerror("Errore", t("Impossibile aprire il template Excel: {e}", e=exc), parent=self.top)
            return
        self._wb = wb
        sheets = list(wb.sheetnames)
        self._sheet_cb["values"] = sheets
        if sheets:
            self._sheet_var.set(sheets[0])
            self._reload_sheet()

    def _reload_sheet(self, _evt=None) -> None:
        for r in self._preview_tv.get_children(""):
            self._preview_tv.delete(r)
        for col in self._preview_tv["columns"]:
            self._preview_tv.heading(col, text="")
            self._preview_tv.column(col, width=0)
        if self._wb is None:
            return
        name = self._sheet_var.get()
        if name not in self._wb.sheetnames:
            return
        ws = self._wb[name]
        # Limit rows/cols for preview performance
        max_col = min(ws.max_column, 26)
        max_row = min(ws.max_row, 200)
        cols_list = [f"C{i}" for i in range(1, max_col + 1)]
        self._preview_tv["columns"] = ["ROW", *cols_list]  # numero di riga, come in Excel
        self._preview_tv.heading("ROW", text="")
        self._preview_tv.column("ROW", width=px(self.top, 44), anchor="e", stretch=False)
        from openpyxl.utils import get_column_letter
        for i, c in enumerate(cols_list, 1):
            letter = get_column_letter(i)
            self._preview_tv.heading(c, text=letter, anchor="w")
            longest = max((len(str(ws.cell(row=r, column=i).value or "")) for r in range(1, max_row + 1)), default=0)
            self._preview_tv.column(c, width=px(self.top, max(80, min(260, 24 + longest * 8))), anchor="w", stretch=False)
        for r_idx in range(1, max_row + 1):
            values = [str(r_idx)]
            for c_idx in range(1, max_col + 1):
                v = ws.cell(row=r_idx, column=c_idx).value
                values.append("" if v is None else str(v))
            self._preview_tv.insert("", "end", iid=f"R{r_idx}", values=values)
        self._current_sheet = name

    def _on_cell_dblclick(self, evt=None) -> None:
        sel = self._tv.selection()
        if not sel:
            messagebox.showinfo("Seleziona mapping",
                                   "Selezionare una riga nella mappatura a sinistra,\n"
                                   "poi doppio click sulla cella corrispondente qui a destra.",
                                   parent=self.top)
            return
        iid = sel[0]
        field, typ, _s, _c, _sep = self._tv.item(iid, "values")
        try:
            preview_item = self._preview_tv.identify_row(evt.y)
            col_idx = int(self._preview_tv.identify_column(evt.x).replace("#", "")) - 1  # tolta la colonna dei numeri
        except Exception:  # noqa: BLE001
            return
        if col_idx < 1 or not preview_item or not preview_item.startswith("R"):
            return
        try:
            row_idx = int(preview_item[1:])
        except ValueError:
            return
        from openpyxl.utils import get_column_letter
        cell_ref = f"{get_column_letter(col_idx)}{row_idx}"
        sheet = getattr(self, "_current_sheet", self._sheet_var.get())
        # Update existing row
        self._tv.item(iid, values=(field, typ, sheet, cell_ref, _sep))
        self._tv.see(iid)

    # --------------------------------------------------------------
    def _collect_mapping(self) -> Dict[str, Any]:
        mapping: Dict[str, Any] = {}
        for iid in self._tv.get_children(""):
            field, shown, sheet, cell, sep = self._tv.item(iid, "values")
            typ = next((k for k in TYPE_LABELS if _type_label(k) == shown), str(shown))
            if not field or not cell:
                continue
            entry: Dict[str, Any] = {"type": str(typ) or "cell",
                                     "sheet": str(sheet) or "",
                                     "cell": str(cell)}
            if typ == "joined_cell" and sep:
                entry["separator"] = "\n" if sep == t("a capo") else str(sep)
            mapping[str(field)] = entry
        return mapping

    def _rows(self) -> list:
        return [tuple(self._tv.item(iid, "values")) for iid in self._tv.get_children("")]

    def _on_save(self) -> None:
        empty = [str(v[0]) for v in self._rows() if not str(v[3]).strip()]
        if empty and not messagebox.askyesno(
                "Campi senza cella",
                t("Questi campi non hanno una cella e non verranno scritti nel file Excel:\n\n{f}\n\nSalvare comunque?",
                  f=", ".join(empty[:15])), parent=self.top):
            return
        by_cell: Dict[Any, list] = {}
        for v in self._rows():
            if str(v[3]).strip():
                by_cell.setdefault((str(v[2]), str(v[3]).strip().upper()), []).append(str(v[0]))
        same = [f"{cell}: {', '.join(names)}" for (_sheet, cell), names in by_cell.items() if len(names) > 1]
        if same and not messagebox.askyesno(
                "Stessa cella",
                t("Più campi scrivono nella stessa cella: nel file resterà solo l'ultimo.\n\n{f}\n\nSalvare comunque?",
                  f="\n".join(same[:10])), default="no", parent=self.top):
            return
        self.new_mapping = self._collect_mapping()
        self.result = True
        self.top.destroy()

    def _on_cancel(self) -> None:
        if self._rows() != self._initial and not messagebox.askyesno(
                "Modifiche non salvate", "Chiudere senza salvare le modifiche alla mappatura?", parent=self.top):
            return
        self.result = False
        self.new_mapping = {}
        self.top.destroy()

    def run(self) -> tuple:
        self.top.wait_window()
        return (self.result, self.new_mapping)
