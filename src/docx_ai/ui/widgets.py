"""Componenti riutilizzabili dell'interfaccia (CustomTkinter)."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import customtkinter as ctk

from .design import C, GAP, PAD, RADIUS, col, font
from .icons import icon
from .i18n import shown_decimal, t

# ---------------------------------------------------------------- pulsanti
_BTN = {
    "primary":   dict(fg_color=C["primary"], hover_color=C["primary_hover"], text_color=C["on_primary"],
                      border_width=0),
    "secondary": dict(fg_color=C["surface"], hover_color=C["surface_alt"], text_color=C["text"],
                      border_width=1, border_color=C["border"]),
    "ghost":     dict(fg_color="transparent", hover_color=C["selection"], text_color=C["text"],
                      border_width=0),
    "danger":    dict(fg_color=C["danger"], hover_color=("#991b1b", "#ef4444"), text_color=("#ffffff", "#1a0606"),
                      text_color_disabled=("#fca5a5", "#7f1d1d"), border_width=0),
    "success":   dict(fg_color=C["success"], hover_color=("#065f46", "#10b981"), text_color=("#ffffff", "#04210f"),
                      border_width=0),
}


def button(parent, text: str, command: Optional[Callable] = None, *, kind: str = "secondary",
           icon_name: Optional[str] = None, height: int = 34, width: int = 0, **kw) -> ctk.CTkButton:
    style = dict(_BTN[kind])
    style.update(kw)
    img = None
    if icon_name:
        img = icon(icon_name, 16, "white" if kind in ("primary", "danger", "success") else "auto")
    return ctk.CTkButton(parent, text=text, command=command, image=img, height=height,
                         width=width or 0, corner_radius=8, font=font("body_b"), **style)


# ---------------------------------------------------------------- card
class Card(ctk.CTkFrame):
    def __init__(self, parent, *, padding: int = PAD, soft: bool = False, **kw):
        kw.setdefault("fg_color", C["surface_alt"] if soft else C["surface"])
        kw.setdefault("border_color", C["border"])
        kw.setdefault("border_width", 1)
        kw.setdefault("corner_radius", RADIUS)
        super().__init__(parent, **kw)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=padding, pady=padding)


def title(parent, text: str, subtitle: str = "", *, size: str = "h1") -> ctk.CTkFrame:
    box = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(box, text=text, font=font(size), text_color=C["text"], anchor="w").pack(anchor="w")
    if subtitle:
        lbl = ctk.CTkLabel(box, text=subtitle, font=font("body"), text_color=C["text_muted"],
                           anchor="w", justify="left", wraplength=900)
        lbl.pack(anchor="w", pady=(2, 0), fill="x")
        _autowrap(lbl, box)
    return box


def _autowrap(label: ctk.CTkLabel, container: tk.Misc, margin: int = 8) -> None:
    def _on(e):
        w = max(e.width - margin, 120)
        try:
            label.configure(wraplength=w)
        except tk.TclError:
            pass
    container.bind("<Configure>", _on, add="+")


def label(parent, text: str = "", *, kind: str = "body", muted: bool = False, **kw) -> ctk.CTkLabel:
    kw.setdefault("anchor", "w")
    kw.setdefault("justify", "left")
    kw.setdefault("text_color", C["text_muted"] if muted else C["text"])
    return ctk.CTkLabel(parent, text=text, font=font(kind), **kw)


def hw_summary(hw: Any) -> str:
    """Riga "RAM · CPU · GPU" nella lingua dell'interfaccia."""
    return t("RAM {a} GB libera su {b} GB · CPU {c} core · GPU: {g}", a=shown_decimal(hw.ram_available_gb),
             b=shown_decimal(hw.ram_total_gb),
             c=hw.cpu_cores, g=(", ".join(hw.gpus) or t("nessuna rilevata")) + (" (Vulkan)" if hw.vulkan else ""))


def autowrap(lbl: ctk.CTkLabel, limit: Optional[int] = None) -> ctk.CTkLabel:
    """Manda a capo il testo alla larghezza reale dell'etichetta (con un wraplength
    fisso il testo viene tagliato se lo spazio e' minore, es. con lo zoom di Windows)."""
    inner = getattr(lbl, "_label", None)
    if inner is None:
        return lbl
    state = {"w": 0, "job": None}

    def apply() -> None:
        state["job"] = None
        try:
            w = lbl.winfo_width()
            # isteresi: piccole variazioni (es. barra di scorrimento che compare) non
            # devono innescare un ciclo a-capo -> altezza -> larghezza
            # (se lo spazio diminuisce pero' si riapplica sempre, o il testo resta tagliato)
            if w > 1 and (w < state["w"] - 2 or w >= state["w"] + 40):
                state["w"] = w
                width = w - 8 if limit is None else min(w - 8, limit)
                inner.configure(wraplength=max(40, width))
                box = lbl.master  # l'altezza e' cambiata: il riquadro che scorre deve rimisurarsi
                while box is not None and not isinstance(box, FitScroll):
                    box = box.master
                if box is not None:
                    box.fit()
        except Exception:  # noqa: BLE001
            pass

    def on_configure(_e) -> None:
        if state["job"] is None:
            state["job"] = lbl.after(60, apply)

    lbl.bind("<Configure>", on_configure, add="+")
    return lbl


class Chip(ctk.CTkLabel):
    _refit: Any = None
    TONES = {
        "neutral": (C["surface_alt"], C["text_muted"]),
        "info":    (C["info_soft"], C["link"]),
        "success": (C["success_soft"], C["success"]),
        "warning": (C["warning_soft"], C["warning"]),
        "danger":  (C["danger_soft"], C["danger"]),
    }

    def __init__(self, parent, text: str, tone: str = "neutral", **kw):
        bg, fg = self.TONES.get(tone, self.TONES["neutral"])
        super().__init__(parent, text=f" {text} ", fg_color=bg, text_color=fg, corner_radius=10,
                         font=font("small_b"), height=24, **kw)

    def set(self, text: str, tone: str) -> None:
        bg, fg = self.TONES.get(tone, self.TONES["neutral"])
        self.configure(text=f" {text} ", fg_color=bg, text_color=fg)
        self._full = text
        if self._refit is not None:
            self._refit()

    def shrink_in(self, row: tk.Misc, *others: tk.Misc) -> "Chip":
        """Accorcia il testo con "…" allo spazio lasciato da ``others`` nella riga: un nome lungo
        veniva tagliato da entrambi i lati."""
        self._full = self.cget("text").strip()

        def fit(_e: Any = None) -> None:
            zoom = self._apply_widget_scaling(1.0)
            room = row.winfo_width() - sum(w.winfo_reqwidth() for w in others) - 24 * zoom
            if room < 40:
                return
            inner = self._label
            f = tkfont.Font(font=inner.cget("font"))
            room -= f.measure("  ") + 2 * self._corner_radius * zoom + 4
            shown = self._full
            while len(shown) > 4 and f.measure(shown) > room:
                shown = shown.rstrip("…")[:-1].rstrip() + "…"
            if self.cget("text") != f" {shown} ":
                self.configure(text=f" {shown} ")

        row.bind("<Configure>", fit, add="+")
        self._refit = fit
        return self


# ---------------------------------------------------------------- statistiche
class StatCard(Card):
    def __init__(self, parent, icon_name: str, caption: str, accent: Tuple[str, str], **kw):
        super().__init__(parent, padding=14, **kw)
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x")
        badge = ctk.CTkLabel(row, text="", image=icon(icon_name, 22, "auto"), width=44, height=44,
                             corner_radius=22, fg_color=C["primary_soft"])
        badge.pack(side="left")
        self.value = ctk.CTkLabel(row, text="—", font=font("h2"), text_color=accent, anchor="w")
        self.value.pack(side="left", padx=(12, 0))
        # sotto l'icona e su tutta la larghezza: accanto all'icona veniva tagliata con il testo ingrandito
        autowrap(ctk.CTkLabel(self.body, text=caption, font=font("small"), text_color=C["text_muted"],
                              anchor="w", justify="left", wraplength=200)).pack(fill="x", pady=(6, 0))

    def set(self, value: str) -> None:
        self.value.configure(text=value)


# ---------------------------------------------------------------- stato vuoto
class EmptyState(ctk.CTkFrame):
    def __init__(self, parent, icon_name: str, heading: str, text: str,
                 action: Optional[Tuple[str, Callable]] = None, *, wraplength: int = 420,
                 secondary: Optional[Tuple[str, Callable]] = None, **kw):
        kw.setdefault("fg_color", "transparent")
        super().__init__(parent, **kw)
        circle = ctk.CTkLabel(self, text="", image=icon(icon_name, 40, "primary"), width=88, height=88,
                              corner_radius=44, fg_color=C["primary_soft"])
        circle.pack(pady=(24, 12))
        ctk.CTkLabel(self, text=heading, font=font("h3"), text_color=C["text"]).pack()
        autowrap(ctk.CTkLabel(self, text=text, font=font("body"), text_color=C["text_muted"],
                              wraplength=wraplength, justify="center"), limit=wraplength).pack(fill="x", pady=(4, 12))
        if action:
            button(self, action[0], action[1], kind="primary", icon_name="plus").pack(
                pady=(0, 8 if secondary else 24))
        if secondary:
            button(self, secondary[0], secondary[1], kind="ghost").pack(pady=(0, 24))


# ---------------------------------------------------------------- barra schede
class TabBar(ctk.CTkFrame):
    """Schede con indicatore sottolineato che scorre (animato) sotto quella attiva."""

    def __init__(self, parent, items: Sequence[Tuple[str, str, str]],
                 on_select: Callable[[str], None], **kw):
        kw.setdefault("fg_color", "transparent")
        super().__init__(parent, **kw)
        self._on_select = on_select
        self._buttons: Dict[str, ctk.CTkButton] = {}
        self.current: Optional[str] = None
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x")
        for key, text, icon_name in items:
            b = ctk.CTkButton(row, text=text, image=icon(icon_name, 16), compound="left",
                              fg_color="transparent", hover_color=C["selection"], text_color=C["text_muted"],
                              font=font("body_b"), height=38, corner_radius=8, width=0,
                              command=lambda k=key: self.select(k))
            b.pack(side="left", padx=(0, 4))
            b.bind("<Configure>", lambda e: self._place_bar(animate=False), add="+")
            self._buttons[key] = b
        self._track = tk.Canvas(self, height=3, highlightthickness=0, bd=0, bg=col("bg"))
        self._track.pack(fill="x")
        self._bar = self._track.create_rectangle(0, 0, 0, 3, width=0, fill=col("primary"))
        self._anim: Optional[str] = None
        self.bind("<Configure>", lambda e: self._place_bar(animate=False), add="+")

    def keys(self) -> List[str]:
        return list(self._buttons)

    def select(self, key: str, *, notify: bool = True) -> None:
        if key not in self._buttons:
            return
        self.current = key
        for k, b in self._buttons.items():
            b.configure(text_color=C["link"] if k == key else C["text_muted"])
        self._place_bar(animate=True)
        if notify:
            self._on_select(key)

    def refresh_colors(self) -> None:
        self._track.configure(bg=col("bg"))
        self._track.itemconfigure(self._bar, fill=col("primary"))

    def _target(self) -> Tuple[int, int]:
        b = self._buttons.get(self.current or "")
        if b is None:
            return 0, 0
        x = b.winfo_x() + b.master.winfo_x()
        return x + 6, x + b.winfo_width() - 6

    def _place_bar(self, animate: bool) -> None:
        x1, x2 = self._target()
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        if not animate:
            self._track.coords(self._bar, x1, 0, x2, 3)
            return
        sx1, _, sx2, _ = self._track.coords(self._bar)
        if sx2 - sx1 < 2:  # primo posizionamento: nessuna animazione da zero
            self._track.coords(self._bar, x1, 0, x2, 3)
            return

        def step(i: int = 1, n: int = 8):
            k = 1 - (1 - i / n) ** 3  # ease-out
            self._track.coords(self._bar, sx1 + (x1 - sx1) * k, 0, sx2 + (x2 - sx2) * k, 3)
            if i < n:
                self._anim = self.after(16, lambda: step(i + 1, n))
            else:
                self._anim = None
        step()


# ---------------------------------------------------------------- stepper fasi
class Stepper(ctk.CTkFrame):
    """Indicatore di avanzamento per fasi (in attesa / in corso / ok / errore)."""

    STATE_ICON = {"todo": "circle-dot", "run": "loader-circle", "ok": "circle-check", "err": "circle-x"}
    STATE_COLOR = {"todo": C["text_faint"], "run": C["link"], "ok": C["success"], "err": C["danger"]}

    def __init__(self, parent, steps: Sequence[str], **kw):
        kw.setdefault("fg_color", "transparent")
        super().__init__(parent, **kw)
        self._items: List[Tuple[ctk.CTkLabel, ctk.CTkLabel]] = []
        # le fasi non si tagliano: con poco spazio si accorciano solo i trattini tra l'una e l'altra
        for i, name in enumerate(steps):
            if i:
                ctk.CTkFrame(self, height=2, width=24, fg_color=C["border"]).grid(
                    row=0, column=i * 3 - 1, sticky="ew", padx=3)
                self.columnconfigure(i * 3 - 1, weight=1)
            ic = ctk.CTkLabel(self, text="", image=icon("circle-dot", 16), width=18)
            ic.grid(row=0, column=i * 3)
            lb = ctk.CTkLabel(self, text=name, font=font("small_b"), text_color=C["text_faint"], width=0)
            lb.grid(row=0, column=i * 3 + 1, padx=(2, 0))
            self._items.append((ic, lb))

    def set(self, index: int, state: str) -> None:
        ic, lb = self._items[index]
        tone = {"ok": "auto", "err": "auto", "run": "primary"}.get(state, "auto")
        ic.configure(image=icon(self.STATE_ICON[state], 16, tone))
        lb.configure(text_color=self.STATE_COLOR[state])

    def reset(self) -> None:
        for i in range(len(self._items)):
            self.set(i, "todo")


# ---------------------------------------------------------------- toast
class Toasts:
    """Notifiche in basso a destra, con dissolvenza e azione opzionale."""

    KIND_ICON = {"info": "info", "success": "circle-check", "warning": "triangle-alert", "error": "circle-x"}
    KIND_COLOR = {"info": C["primary"], "success": C["success"], "warning": C["warning"], "error": C["danger"]}

    def __init__(self, root: tk.Misc):
        self.root = root
        self._stack: List[ctk.CTkToplevel] = []
        self._watching = False

    def show(self, message: str, kind: str = "info", *_legacy, action: Optional[Tuple[str, Callable]] = None,
             duration_ms: int = 4200, replaces: str = "") -> None:
        # lo stesso avviso ripetuto (es. piu' opzioni cambiate di fila) sostituisce il precedente e
        # non se ne vedono mai piu' di quattro: la pila copriva mezza finestra
        for old in [x for x in self._stack if getattr(x, "message", None) in (message, replaces)] or self._stack[:-3]:
            self._close(old)
        # con una finestra modale aperta i clic arrivano solo a lei e alle finestre figlie:
        # la notifica nasce da quella, altrimenti il suo pulsante ("Annulla") non rispondeva
        owner = self.root
        try:
            grab = self.root.grab_current()
            if grab is not None:
                owner = grab.winfo_toplevel()
        except (tk.TclError, KeyError):
            pass
        try:
            top = ctk.CTkToplevel(owner)
        except tk.TclError:
            return
        top.message = message  # type: ignore[attr-defined]
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        try:
            top.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        frame = ctk.CTkFrame(top, fg_color=C["surface"], border_color=self.KIND_COLOR.get(kind, C["primary"]),
                             border_width=2, corner_radius=10)
        frame.pack(fill="both", expand=True)
        ctk.CTkLabel(frame, text="", image=icon(self.KIND_ICON.get(kind, "info"), 18)).pack(
            side="left", padx=(12, 6), pady=10)
        ctk.CTkLabel(frame, text=message, font=font("body"), text_color=C["text"], wraplength=320,
                     justify="left").pack(side="left", padx=(0, 10), pady=10)
        if action:
            def _act():
                self._close(top)
                action[1]()
            ctk.CTkButton(frame, text=action[0], command=_act, width=0, height=28, font=font("small_b"),
                          fg_color=C["primary_soft"], text_color=C["link"], hover_color=C["selection"]
                          ).pack(side="left", padx=(0, 10))
            duration_ms = max(duration_ms, 7000)
        if owner is not self.root:
            ends = time.monotonic() + duration_ms / 1000

            def _orphan(e) -> None:
                # chiusa la finestra insieme alla notifica: il messaggio resta sulla principale
                if e.widget is top and top in self._stack:
                    self._stack.remove(top)
                    left = int((ends - time.monotonic()) * 1000)
                    if left > 500:
                        self.root.after(10, lambda: self.show(message, kind, duration_ms=left))
            top.bind("<Destroy>", _orphan, add="+")
        top.bind("<Button-1>", lambda e: self._close(top))
        self._stack.append(top)
        self._layout()
        if not self._watching:
            self._watching = True
            self.root.after(250, self._watch)
        self._fade(top, 0.0, 0.97, 0.12)
        top.expire = top.after(  # type: ignore[attr-defined]
            duration_ms, lambda: self._fade(top, 0.97, 0.0, -0.12, then=lambda: self._close(top)))

    def _fade(self, top, a, end, stepv, then=None):
        try:
            if not top.winfo_exists():
                return
            a = max(0.0, min(1.0, a + stepv))
            top.attributes("-alpha", a)
            if (stepv > 0 and a < end) or (stepv < 0 and a > end):
                top.fading = top.after(16, lambda: self._fade(top, a, end, stepv, then))
            elif then:
                then()
        except tk.TclError:
            pass

    def _close(self, top) -> None:
        if top in self._stack:
            self._stack.remove(top)
        try:
            # un timer rimasto dopo la chiusura puo' chiamare la funzione sbagliata: Tk riusa i nomi
            for timer in (getattr(top, "expire", None), getattr(top, "fading", None)):
                if timer:
                    top.after_cancel(timer)
            top.destroy()
        except tk.TclError:
            pass
        self._layout()

    def _watch(self) -> None:
        """Finestre che si aprono, si chiudono o si spostano: le notifiche le seguono."""
        self._watching = bool(self._stack)
        if self._watching:
            self._layout()
            self.root.after(250, self._watch)

    def _anchor(self) -> Tuple[tk.Misc, int]:
        """(finestra a cui agganciarsi, spazio da lasciare libero in basso): con una finestra di
        dialogo aperta sopra i suoi pulsanti, che altrimenti restavano coperti."""
        try:
            grab = self.root.grab_current()
            if grab is not None:
                win = grab.winfo_toplevel()
                if win is not self.root and win.winfo_viewable() and not win.overrideredirect():
                    return win, 72
        except (tk.TclError, KeyError, AttributeError):
            pass
        return self.root, 92  # sopra la barra dei pulsanti dello Storico

    def _layout(self) -> None:
        try:
            self.root.update_idletasks()
            win, bottom = self._anchor()
            rx = win.winfo_rootx() + win.winfo_width()
            y = win.winfo_rooty() + win.winfo_height() - bottom
        except tk.TclError:
            return
        for top in reversed(self._stack):
            try:
                top.update_idletasks()
                w, h = top.winfo_reqwidth(), top.winfo_reqheight()
                y -= h + 8
                top.geometry(f"+{rx - w - 24}+{y}")
            except tk.TclError:
                pass


def elide(lbl: ctk.CTkLabel, text: str) -> ctk.CTkLabel:
    """Testo su una riga accorciato con "…" alla larghezza reale (senza, veniva tagliato a meta' lettera)."""
    lbl.configure(text="")
    state: Dict[str, Any] = {"w": 0, "job": None}

    def apply() -> None:
        state["job"] = None
        try:
            _apply()
        except tk.TclError:
            pass

    def _apply() -> None:
        w = lbl.winfo_width()
        # un pixel in piu' o in meno dovuto al testo stesso non deve far ripartire il calcolo:
        # la scheda oscillava tra due larghezze e l'app restava bloccata per sempre
        if w <= 1 or state["w"] <= w < state["w"] + 8:
            return
        state["w"] = w
        inner = getattr(lbl, "_label", lbl)
        f = tkfont.Font(font=inner.cget("font"))
        room = w - 8
        shown = text
        if room > 20 and f.measure(text) > room:
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                lo, hi = (mid, hi) if f.measure(text[:mid].rstrip() + "…") <= room else (lo, mid - 1)
            shown = text[:lo].rstrip() + "…"
        if inner.cget("text") != shown:
            inner.configure(text=shown)
        # l'etichetta occupa qualche pixel piu' del testo misurato (cresce con lo zoom)
        while shown.endswith("…") and len(shown) > 4 and inner.winfo_reqwidth() > w:
            shown = shown[:-2].rstrip() + "…"
            inner.configure(text=shown)

    def on_configure(_e: Any) -> None:
        if state["job"] is None:
            state["job"] = lbl.after(20, apply)

    lbl.bind("<Configure>", on_configure, add="+")
    return lbl


def scrollable(parent, **kw) -> ctk.CTkScrollableFrame:
    return FitScroll(parent, stretch=False, **kw)


class FitScroll(ctk.CTkScrollableFrame):
    """Riquadro che riempie lo spazio disponibile e scorre (con barra) solo quando il
    contenuto non ci sta: finestra bassa, testo ingrandito. Con ``stretch=False`` il contenuto
    tiene la sua altezza naturale e la barra segue da sola ogni modifica (elenchi)."""

    def __init__(self, parent, *, stretch: bool = True, **kw):
        kw.setdefault("fg_color", "transparent")
        super().__init__(parent, **kw)
        self._stretch = stretch
        self._fit_job: Optional[str] = None
        self._bar_shown = True
        self._parent_canvas.bind("<Configure>", lambda e: self.fit(), add="+")
        # su una scheda nascosta Tk non ridisegna: le misure cambiate si applicano quando riappare
        self._parent_canvas.bind("<Map>", lambda e: self.fit(), add="+")
        self.bind("<Configure>", lambda e: self.fit(), add="+")

    def _create_grid(self) -> None:
        super()._create_grid()
        if self._parent_frame.cget("border_width"):  # la barra copriva la cornice destra del riquadro
            self._scrollbar.grid_configure(padx=(0, round(self._apply_widget_scaling(4))))

    def fit(self) -> None:
        """Da richiamare quando il contenuto cambia altezza."""
        if self._fit_job is None:
            self._fit_job = self.after(30, self._fit)

    def show_end(self) -> None:
        if self._bar_shown:
            self._parent_canvas.yview_moveto(1)

    def _fit(self) -> None:
        self._fit_job = None
        try:
            view = self._parent_canvas.winfo_height()
            need = self.winfo_reqheight()
            if view <= 1:
                return
            # con la larghezza di prima i testi allineati a destra finivano tagliati sotto la barra
            self._parent_canvas.itemconfigure(self._create_window_id, width=self._parent_canvas.winfo_width())
            if self._stretch:
                self._parent_canvas.itemconfigure(self._create_window_id, height=max(view, need))
            show = need > view
            if show != self._bar_shown:
                self._bar_shown = show
                (self._scrollbar.grid if show else self._scrollbar.grid_remove)()
                if not show:
                    self._parent_canvas.yview_moveto(0)
            self._parent_canvas.configure(scrollregion=(0, 0, 0, max(view, need)))
        except tk.TclError:
            pass


def clear(box: tk.Misc) -> None:
    """Svuota un riquadro prima di riempirlo di nuovo. Se era scorso in basso e il nuovo contenuto e'
    piu' corto, Tk non lo ridisegna e resta un vuoto: il riquadro che scorre va rimisurato."""
    for w in box.winfo_children():
        w.destroy()
    while box is not None and not isinstance(box, FitScroll):
        box = box.master  # type: ignore[assignment]
    if box is not None:
        box.fit()


def separator(parent) -> ctk.CTkFrame:
    return ctk.CTkFrame(parent, height=1, fg_color=C["border"])


def section(parent, heading: str, sub: str = "") -> ctk.CTkFrame:
    f = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(f, text=heading, font=font("h4"), text_color=C["text"], anchor="w").pack(anchor="w")
    if sub:
        autowrap(ctk.CTkLabel(f, text=sub, font=font("small"), text_color=C["text_muted"], anchor="w",
                              justify="left", wraplength=560)).pack(fill="x")
    return f


__all__ = ["button", "Card", "title", "label", "Chip", "StatCard", "EmptyState", "TabBar", "Stepper",
           "Toasts", "scrollable", "FitScroll", "clear", "separator", "section", "t", "GAP", "PAD"]
