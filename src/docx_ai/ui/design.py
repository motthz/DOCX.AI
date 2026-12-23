"""Design system dell'interfaccia (CustomTkinter).

- Token colore come coppie (chiaro, scuro): CustomTkinter sceglie in base al tema.
- Scala tipografica unica (Segoe UI Variable su Windows 11, Segoe UI altrimenti).
- Tema: "light" | "dark" | "system" (segue Windows), titlebar scura nativa.
- Sincronizza la palette legacy (theme.COLORS) usata dalle finestre Tk esistenti,
  cosi' anche loro si aprono nel tema corrente.
"""

from __future__ import annotations

import itertools
import sys
import tkinter as tk
from typing import Dict, Optional, Tuple

import customtkinter as ctk

from . import theme as legacy

Color = Tuple[str, str]


def _skip_forced_layout() -> None:
    """CTkScrollbar e CTkOptionMenu chiudono ogni ridisegno con update_idletasks():
    ricalcolo dell'impaginazione di TUTTA la finestra, ripetuto a ogni movimento della
    barra durante la costruzione di una pagina (circa 2/3 del tempo di apertura delle
    schede). Senza, Tk ridisegna comunque appena libero, una volta sola."""
    for cls in (ctk.CTkScrollbar, ctk.CTkOptionMenu):
        draw = cls._draw
        if getattr(draw, "_no_forced_layout", False):
            continue

        def _draw(self, *a, _draw=draw, **k):
            canvas = getattr(self, "_canvas", None)
            if canvas is not None and "update_idletasks" not in vars(canvas):
                canvas.update_idletasks = lambda: None
            return _draw(self, *a, **k)

        _draw._no_forced_layout = True  # type: ignore[attr-defined]
        cls._draw = _draw


_skip_forced_layout()


def _unique_command_names() -> None:
    """Tkinter chiama i comandi con l'indirizzo di memoria della funzione. Distrutto un pannello,
    l'indirizzo passa a un comando nuovo e un ``after`` rimasto in sospeso eseguiva quello: nell'editor
    visuale il tipo di un campo diventava "Elenco" (ultima voce del menu) senza toccarlo.
    Con un numero progressivo nel nome, un ``after`` orfano non trova piu' nulla da eseguire."""
    register = tk.Misc._register
    if getattr(register, "_unique_names", False):
        return
    numbers = itertools.count(1)

    def _register(self, func, subst=None, needcleanup=1):
        def call(*args):
            return func(*args)

        call.__name__ = f"{getattr(func, '__name__', 'comando')}_{next(numbers)}"
        return register(self, call, subst, needcleanup)

    _register._unique_names = True  # type: ignore[attr-defined]
    tk.Misc._register = tk.Misc.register = _register  # type: ignore[attr-defined,method-assign,assignment]


_unique_command_names()


def _keep_thin_lines() -> None:
    """Sotto il 100% CustomTkinter tronca 1 pixel a 0: sparivano cornici e separatori, e i campi di testo
    bianchi su bianco non si vedevano piu'."""
    from customtkinter.windows.widgets.core_widget_classes import CTkBaseClass
    from customtkinter.windows.widgets.scaling import CTkScalingBaseClass
    scale = CTkScalingBaseClass._apply_widget_scaling
    if getattr(scale, "_keeps_thin_lines", False):
        return

    def _apply_widget_scaling(self, value):
        size = scale(self, value) or (1 if value > 0 else 0)
        # numeri interi: con i decimali le Canvas di Tk dipendono dalla virgola del sistema
        return round(size) if abs(size - round(size)) < 1e-6 else size

    def _update_dimensions_event(self, event):
        # la misura convertita e riconvertita con i troncamenti veniva disegnata 1-3 pixel piu' piccola del
        # vero: restava una riga grigia attorno ai selettori con il testo non al 100%
        if (self._apply_widget_scaling(self._current_width) != event.width
                or self._apply_widget_scaling(self._current_height) != event.height):
            self._current_width = self._reverse_widget_scaling(float(event.width))
            self._current_height = self._reverse_widget_scaling(float(event.height))
            self._draw(no_color_updates=True)

    _apply_widget_scaling._keeps_thin_lines = True  # type: ignore[attr-defined]
    CTkScalingBaseClass._apply_widget_scaling = _apply_widget_scaling
    CTkBaseClass._update_dimensions_event = _update_dimensions_event
    draw = ctk.CTkEntry._draw

    def _draw(self, no_color_updates=False):
        draw(self, no_color_updates)
        # la cornice ha sempre altezza pari: con un campo dispari il testo ne copriva la riga inferiore
        drawn = int(self._apply_widget_scaling(self._current_height)) // 2 * 2
        line = self._apply_widget_scaling(self._border_width)
        self._entry.grid_configure(pady=(line, max(self.winfo_height() - drawn, 1) + line))

    ctk.CTkEntry._draw = _draw


_keep_thin_lines()

# ---------------------------------------------------------------- colori
# Contrasti verificati WCAG AA (>= 4.5:1 testo normale) su bg e surface.
C: Dict[str, Color] = {
    "bg":            ("#f4f6fb", "#0b1120"),
    "surface":       ("#ffffff", "#131c2e"),
    "surface_alt":   ("#f8fafc", "#18233a"),
    "sidebar":       ("#eef2f8", "#0f172a"),
    "border":        ("#e2e8f0", "#253247"),
    "text":          ("#0f172a", "#e8edf5"),
    "text_muted":    ("#475569", "#a3b1c6"),
    "text_faint":    ("#64748b", "#8394ab"),
    "primary":       ("#2563eb", "#2563eb"),  # sfondi/pulsanti; per i testi blu usare "link"
    "primary_hover": ("#1d4ed8", "#1d4ed8"),
    "primary_soft":  ("#e8efff", "#1a2a4d"),
    "on_primary":    ("#ffffff", "#ffffff"),
    "success":       ("#047857", "#34d399"),
    "success_soft":  ("#e7f8f0", "#11352b"),
    "warning":       ("#b45309", "#fbbf24"),
    "warning_soft":  ("#fff6e5", "#3a2c0e"),
    "danger":        ("#b91c1c", "#f87171"),
    "danger_soft":   ("#fdecec", "#3d1518"),
    "info_soft":     ("#eef4ff", "#16233f"),
    "link":          ("#2563eb", "#7cb0ff"),
    "header":        ("#0f172a", "#060b16"),
    "header_text":   ("#ffffff", "#ffffff"),
    "header_muted":  ("#cbd5e1", "#94a3b8"),
    "selection":     ("#dbe7ff", "#22355e"),
}


def col(name: str) -> str:
    """Colore effettivo nel tema corrente (per widget Tk non-CTk)."""
    light, dark = C[name]
    return dark if ctk.get_appearance_mode() == "Dark" else light


# ---------------------------------------------------------------- font
FONT_FAMILY = "Segoe UI Variable Text" if sys.platform == "win32" else "Segoe UI"
FONT_DISPLAY = "Segoe UI Variable Display" if sys.platform == "win32" else "Segoe UI"
TYPE_SCALE = {
    "display": (FONT_DISPLAY, 26, "bold"),
    "h1":      (FONT_DISPLAY, 22, "bold"),
    "h2":      (FONT_DISPLAY, 18, "bold"),
    "h3":      (FONT_FAMILY, 15, "bold"),
    "h4":      (FONT_FAMILY, 13, "bold"),
    "body":    (FONT_FAMILY, 13, "normal"),
    "body_b":  (FONT_FAMILY, 13, "bold"),
    "small":   (FONT_FAMILY, 12, "normal"),
    "small_b": (FONT_FAMILY, 12, "bold"),
    "caption": (FONT_FAMILY, 11, "normal"),
    "mono":    ("Cascadia Mono" if sys.platform == "win32" else "Consolas", 12, "normal"),
}
_FONT_CACHE: Dict[str, ctk.CTkFont] = {}


def font(key: str = "body") -> ctk.CTkFont:
    if key not in _FONT_CACHE:
        fam, size, weight = TYPE_SCALE[key]
        _FONT_CACHE[key] = ctk.CTkFont(family=fam, size=size, weight=weight)
    return _FONT_CACHE[key]


def ensure_font_family(root: tk.Misc) -> None:
    """Segoe UI Variable esiste solo su Windows 11: altrimenti Segoe UI."""
    global FONT_FAMILY, FONT_DISPLAY
    try:
        families = set(root.tk.call("font", "families"))
    except tk.TclError:
        return
    if FONT_FAMILY not in families:
        FONT_FAMILY = FONT_DISPLAY = "Segoe UI"
        for k, (fam, size, weight) in list(TYPE_SCALE.items()):
            if fam.startswith("Segoe UI Variable"):
                TYPE_SCALE[k] = ("Segoe UI", size, weight)


# ---------------------------------------------------------------- spaziatura
PAD = 16
GAP = 12
RADIUS = 12

# ---------------------------------------------------------------- tema
_LEGACY_LIGHT = dict(legacy.COLORS)
_LEGACY_DARK = {
    **legacy.DARK_COLORS,
    "white": "#131c2e",
    "card_bg": "#131c2e",
    "bg": "#0b1120",
    "text": "#e8edf5",
    "muted": "#a3b1c6",
    "primary_50": "#1a2a4d",
    "primary_100": "#24407d",
    "primary_900": "#e3edff",
    "success_50": "#11352b",
    "warning_50": "#3a2c0e",
    "danger_50": "#3d1518",
}


def effective_mode() -> str:
    return "dark" if ctk.get_appearance_mode() == "Dark" else "light"


def apply_appearance(mode: str, root: Optional[tk.Misc] = None,
                     legacy_theme: Optional["legacy.ModernTheme"] = None) -> str:
    """Applica il tema ("light" | "dark" | "system") e lo propaga ovunque."""
    mode = mode if mode in ("light", "dark", "system") else "system"
    ctk.set_appearance_mode(mode)
    if mode == "system":
        # CustomTkinter legge il tema di Windows solo poco dopo: bordi e finestre Tk prendevano
        # ancora i colori del tema precedente
        ctk.AppearanceModeTracker.init_appearance_mode()
    eff = effective_mode()
    legacy.COLORS.clear()
    legacy.COLORS.update(_LEGACY_DARK if eff == "dark" else _LEGACY_LIGHT)
    if legacy_theme is not None:
        try:
            legacy_theme.theme_name = eff
            legacy_theme._configure_styles()
        except Exception:  # noqa: BLE001
            pass
    if root is not None:
        set_dark_titlebar(root, eff == "dark")
    return eff


def set_dark_titlebar(window: tk.Misc, dark: bool) -> None:
    """Titlebar scura nativa (Windows 10 1809+ / 11) via DWM."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (nuovo, vecchio)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:  # noqa: BLE001
        pass


MIN_SIZE = (1050, 560)  # finestra minima al 100%


def set_ui_scale(factor: float, root: Optional[tk.Misc] = None) -> None:
    """Dimensione del testo/interfaccia regolabile (accessibilita')."""
    factor = max(0.8, min(1.6, float(factor)))
    ctk.set_widget_scaling(factor)
    legacy.set_font_scale(factor, max(1.0, screen_room(root)[1] / 700) if root is not None else 9.0)


def screen_room(root: tk.Misc) -> Tuple[float, float]:
    """Spazio utile dello schermo nelle unita' di CustomTkinter (tolti zoom di Windows e barra)."""
    dpi = ctk.ScalingTracker.get_window_scaling(root) or 1.0
    return root.winfo_screenwidth() / dpi, (root.winfo_screenheight() - 70) / dpi


def max_ui_scale(root: tk.Misc) -> float:
    """Ingrandimento massimo con cui la finestra ci sta ancora: oltre, le schede in alto
    (Impostazioni compresa) uscivano dallo schermo e non si poteva piu' tornare indietro."""
    return max(1.0, min(1.6, int(screen_room(root)[0] / MIN_SIZE[0] * 10 + 1e-6) / 10))


def user_scale() -> float:
    """Dimensione del testo scelta dall'utente (1.0 = 100%)."""
    try:
        return float(ctk.ScalingTracker.widget_scaling) or 1.0
    except Exception:  # noqa: BLE001
        return 1.0


def tk_font(family: str, size: int, *style: str) -> tuple:
    """Carattere in punti per un widget Tk: quelli non seguivano "Dimensione del testo"
    (fonti della revisione, guida e suggerimenti restavano al 100%)."""
    return (family, max(7, round(size * user_scale())), *style)


def canvas_font(key: str = "body", win: Optional[tk.Misc] = None) -> tuple:
    """Come ``font`` ma per il testo disegnato su un canvas, che CustomTkinter non ingrandisce."""
    family, size, weight = TYPE_SCALE[key]
    zoom = ctk.ScalingTracker.get_window_scaling(win) if win is not None else 1.0
    return family, -round(size * user_scale() * (zoom or 1.0)), weight


def init_ctk() -> None:
    ctk.set_default_color_theme("blue")
    # I controlli senza colori espliciti (menu a tendina, interruttori, selettori) usavano
    # l'azzurro e i grigi predefiniti di CustomTkinter: testo bianco su grigio poco
    # leggibile (contrasto 2,7:1) e un blu diverso da quello dell'app.
    for cls, values in _CTK_THEME.items():
        ctk.ThemeManager.theme.setdefault(cls, {}).update({k: list(v) for k, v in values.items()})


_CTK_THEME: Dict[str, Dict[str, Color]] = {
    "CTkEntry": {"fg_color": C["surface"], "border_color": ("#cbd5e1", "#334155"), "text_color": C["text"],
                 "placeholder_text_color": C["text_faint"]},
    "CTkTextbox": {"fg_color": C["surface"], "border_color": ("#cbd5e1", "#334155"), "text_color": C["text"]},
    "CTkOptionMenu": {"fg_color": C["primary_soft"], "button_color": C["primary_soft"],
                      "button_hover_color": C["selection"], "text_color": C["text"],
                      "text_color_disabled": C["text_faint"]},
    "CTkComboBox": {"fg_color": C["surface"], "border_color": ("#cbd5e1", "#334155"),
                    "button_color": ("#cbd5e1", "#334155"), "button_hover_color": ("#94a3b8", "#475569"),
                    "text_color": C["text"], "text_color_disabled": C["text_faint"]},
    "CTkSegmentedButton": {"fg_color": ("#dde4ee", "#1e2a40"), "selected_color": ("#b8cfff", "#2563eb"),
                           "selected_hover_color": ("#a5c1ff", "#1d4ed8"), "text_color": C["text"],
                           "text_color_disabled": C["text_faint"], "unselected_color": ("#dde4ee", "#1e2a40"),
                           "unselected_hover_color": ("#cbd5e1", "#2b3a55")},
    "CTkSwitch": {"progress_color": C["primary"], "fg_color": ("#94a3b8", "#475569"),
                  "button_color": ("#475569", "#e8edf5"), "button_hover_color": ("#334155", "#ffffff"),
                  "text_color": C["text"]},
    "CTkSlider": {"progress_color": C["primary"], "button_color": C["primary"],
                  "button_hover_color": C["primary_hover"], "fg_color": ("#cbd5e1", "#334155")},
    "CTkCheckBox": {"fg_color": C["primary"], "hover_color": C["primary_hover"],
                    "border_color": ("#94a3b8", "#475569"), "text_color": C["text"]},
    "CTkRadioButton": {"fg_color": C["primary"], "hover_color": C["primary_hover"],
                       "border_color": ("#94a3b8", "#475569"), "text_color": C["text"]},
    "CTkProgressBar": {"progress_color": C["primary"], "fg_color": ("#cbd5e1", "#334155")},
    "CTkScrollbar": {"button_color": ("#b6c2d2", "#3b4a63"), "button_hover_color": ("#94a3b8", "#56678a")},
    "DropdownMenu": {"fg_color": C["surface"], "hover_color": C["selection"], "text_color": C["text"]},
}
