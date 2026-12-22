"""Guida in-app: visualizza docs/guida-utente.md (o user-guide.md in inglese).

Markdown supportato: titoli, grassetto, `codice`, elenchi, citazioni, tabelle,
immagini. Indice laterale cliccabile e ricerca nel testo.
"""

from __future__ import annotations

import re
import sys
import tkinter as tk
from pathlib import Path
from typing import Any, Iterator, List, Tuple

import customtkinter as ctk
from PIL import Image, ImageTk

from ..design import C, col, tk_font
from ..i18n import current_language, t
from ..widgets import FitScroll, button
from ..theme import px
from .base import Dialog


def docs_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    cands = [Path(meipass) / "docs"] if meipass else []
    cands.append(Path(__file__).resolve().parents[4] / "docs")
    return next((c for c in cands if c.is_dir()), cands[-1])


def _blocks(lines: List[str]) -> Iterator[Tuple[str, str]]:
    """Righe del Markdown raggruppate in blocchi: un paragrafo o una voce d'elenco scritti su
    piu' righe tornano un testo solo (riga per riga, gli elenchi uscivano spezzati e mescolati)."""
    kind, text = "", ""
    for raw in [*lines, ""]:
        line = raw.strip()
        img = re.match(r"!\[[^\]]*\]\(([^)]+)\)", line)
        head = re.match(r"(#{1,3})\s+(.*)", line)
        item = re.match(r"([-*]|\d+\.)\s+(.*)", line)
        if line.startswith(">"):
            new = "quote"
            line = line.lstrip("> ")
        elif item:
            new = "li2" if raw.startswith((" ", "\t")) else "li"
            line = ("•  " if item.group(1) in "-*" else item.group(1) + " ") + item.group(2)
        else:
            new = ""
        single = img or head or line.startswith("|") or not line
        if kind and (single or item or (new == "quote") != (kind == "quote")):
            yield kind, text
            kind, text = "", ""
        if img:
            yield "img", img.group(1)
        elif head:
            yield f"h{len(head.group(1))}", head.group(2)
        elif line.startswith("|"):
            yield "row", line
        elif line:
            text = f"{text} {line}" if kind else line
            kind = kind or new or "p"


class GuideDialog(Dialog):
    def __init__(self, master: tk.Misc, win: Any = None):
        super().__init__(master, t("Guida"), width=1180, height=860, icon_name="circle-help", modal=False)
        name = "user-guide.md" if current_language() == "en-US" else "guida-utente.md"
        self.path = docs_dir() / name
        self._images: List[ImageTk.PhotoImage] = []
        self.win = win

        self.body.columnconfigure(1, weight=1)
        self.body.rowconfigure(1, weight=1)
        self.search = ctk.CTkEntry(self.body, placeholder_text=t("Cerca nella guida…"), height=32)
        self.search.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self._hits: List[str] = []
        self._query = ""
        self.search.bind("<Return>", lambda e: self.find(), add="+")
        self.toc = FitScroll(self.body, stretch=False, width=240, fg_color=C["surface"])
        self.toc.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        frame = ctk.CTkFrame(self.body, fg_color=C["surface"], corner_radius=10)
        frame.grid(row=1, column=1, sticky="nsew")
        self.text = tk.Text(frame, wrap="word", relief="flat", bd=0, padx=28, pady=20, bg=col("surface"),
                            fg=col("text"), font=tk_font("Segoe UI", 11), spacing1=2, spacing3=4, cursor="arrow",
                            highlightthickness=0)
        sb = ctk.CTkScrollbar(frame, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(fill="both", expand=True)
        self._tags()
        self.render()
        self.text.configure(state="disabled")
        button(self.footer, t("Chiudi"), self.close).pack(side="right", padx=20, pady=12)
        self.bind("<Control-f>", lambda e: self.search.focus_set())

    def _tags(self) -> None:
        tx = self.text
        tx.tag_configure("h1", font=tk_font("Segoe UI", 20, "bold"), spacing1=6, spacing3=10)
        tx.tag_configure("h2", font=tk_font("Segoe UI", 15, "bold"), spacing1=16, spacing3=6, foreground=col("link"))
        tx.tag_configure("h3", font=tk_font("Segoe UI", 12, "bold"), spacing1=10, spacing3=4)
        tx.tag_configure("p", spacing3=8)
        tx.tag_configure("b", font=tk_font("Segoe UI", 11, "bold"))
        tx.tag_configure("i", font=tk_font("Segoe UI", 11, "italic"))
        tx.tag_configure("code", font=tk_font("Cascadia Mono", 10), background=col("surface_alt"))
        tx.tag_configure("quote", lmargin1=px(tx, 18), lmargin2=px(tx, 18), foreground=col("text_muted"),
                         background=col("info_soft"))
        tx.tag_configure("li", lmargin1=px(tx, 18), lmargin2=px(tx, 34), spacing3=6)
        tx.tag_configure("li2", lmargin1=px(tx, 40), lmargin2=px(tx, 56), spacing3=6)
        # seconda colonna allineata anche quando va a capo
        tab = px(tx, 230)
        tx.tag_configure("table", tabs=(tab,), lmargin1=10, lmargin2=tab, spacing3=6)
        tx.tag_configure("hit", background=col("warning_soft"))
        tx.tag_configure("current", background=col("primary"), foreground="#ffffff")

    def _inline(self, line: str, base: tuple = ()) -> None:
        for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)", line):
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                self.text.insert("end", part[2:-2], base + ("b",))
            elif part.startswith("`") and part.endswith("`") and len(part) > 2:
                self.text.insert("end", part[1:-1], base + ("code",))
            elif part.startswith("*") and part.endswith("*") and len(part) > 2:
                self.text.insert("end", part[1:-1], base + ("i",))
            elif part:
                self.text.insert("end", part, base)

    def _image(self, rel: str) -> None:
        p = self.path.parent / rel
        try:
            with Image.open(p) as im:
                im = im.copy()
            im.thumbnail((760, 760))
            img = ImageTk.PhotoImage(im)
            self._images.append(img)
            self.text.image_create("end", image=img, padx=4, pady=6)
            self.text.insert("end", "\n")
        except OSError:
            pass

    def render(self) -> None:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            self.text.insert("end", t("Guida non trovata."))
            return
        header = True
        for kind, body in _blocks(lines):
            if kind == "row":
                cells = [c.strip() for c in body.strip("|").split("|")]
                if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    header = False
                    continue
                for i, cell in enumerate(cells):
                    self._inline(("\t" if i else "") + cell, ("table", "b") if header else ("table",))
                self.text.insert("end", "\n", ("table",))
                continue
            header = True
            if kind == "img":
                self._image(body)
            elif kind in ("h1", "h2", "h3"):
                mark = self.text.index("end-1c")
                self.text.insert("end", body + "\n", (kind,))
                if kind == "h2":
                    ctk.CTkButton(self.toc, text=body, anchor="w", fg_color="transparent",
                                  hover_color=C["selection"], text_color=C["text"], height=28,
                                  command=lambda i=mark: self.text.yview(i)).pack(fill="x")
            else:
                self._inline(body, (kind,))
                self.text.insert("end", "\n", (kind,))

    def find(self) -> None:
        """Evidenzia i risultati e porta al primo; Invio di nuovo passa al successivo."""
        q = self.search.get().strip()
        if q and q == self._query and self._hits:
            self._hits.append(self._hits.pop(0))
            self._show_hit()
            return
        self._query, self._hits = q, []
        self.text.tag_remove("hit", "1.0", "end")
        self.text.tag_remove("current", "1.0", "end")
        if not q:
            return
        start = "1.0"
        while True:
            pos = self.text.search(q, start, stopindex="end", nocase=True)
            if not pos:
                break
            start = f"{pos}+{len(q)}c"
            self.text.tag_add("hit", pos, start)
            self._hits.append(pos)
        if self._hits:
            self._show_hit()
        elif self.win is not None:
            self.win.toast(t("Nessun risultato per «{q}» nella guida.", q=q), "info")

    def _show_hit(self) -> None:
        pos = self._hits[0]
        self.text.tag_remove("current", "1.0", "end")
        self.text.tag_add("current", pos, f"{pos}+{len(self._query)}c")
        self.text.see(pos)
