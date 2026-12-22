"""Finestra principale (CustomTkinter): intestazione, barra laterale moduli,
schede caricate al primo utilizzo, barra di stato, scorciatoie e stato persistente."""

from __future__ import annotations

import gc
import logging
import os
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk

from ..module_manager import LoadedModule
from . import design
from .assets import apply_window_icon, asset_path
from .design import C, font
from .i18n import install_tk_translator, set_language, t
from .icons import icon
from .widgets import TabBar, Toasts

LOG = logging.getLogger(__name__)

PAGES = [
    ("home", "Home", "house"),
    ("report", "Compila", "file-text"),
    ("history", "Storico", "history"),
    ("module", "Modulo", "package"),
    ("documents", "Documenti AI", "sparkles"),
    ("settings", "Impostazioni", "settings"),
]


SIDEBAR_MIN = 220
SIDEBAR_MAX = 520


def sidebar_width(value: Any) -> int:
    """Larghezza della barra dei moduli (pixel logici) sempre leggibile."""
    try:
        w = int(float(value))
    except (TypeError, ValueError):
        return 300
    return 300 if w < SIDEBAR_MIN else min(SIDEBAR_MAX, w)


def collect_on_main_thread(root: tk.Misc, every_ms: int = 1000) -> None:
    """Pulizia automatica della memoria solo nel thread della finestra: se partiva in un thread di
    lavoro eliminava variabili Tk, che aspettano la finestra mentre la finestra aspettava il
    thread, e l'app restava bloccata per sempre (raro, all'avvio di un'operazione AI)."""
    gc.disable()

    def tick() -> None:
        counts, limits = gc.get_count(), gc.get_threshold()
        for gen in (2, 1, 0):
            if counts[gen] > limits[gen]:
                gc.collect(gen)
                break
        root.after(every_ms, tick)

    root.after(every_ms, tick)


class MainWindow:
    def __init__(self, app: Any):
        self.app = app
        self.config = app.config
        self.db = app.db
        self.mm = app.module_manager
        self.reports = app.reports
        self.settings = app.settings
        self.ai = app.ai_service

        set_language(self.settings.get("ui.lang"))
        install_tk_translator()
        design.init_ctk()
        design.set_ui_scale(float(self.settings.get("ui.scale")))
        saved = self.settings.get("llm.profile")
        if saved in self.config.available_profiles():
            self.config.set_profile(saved)

        self.root = ctk.CTk()
        collect_on_main_thread(self.root)
        design.ensure_font_family(self.root)
        self.root.title("DOCX.AI")
        apply_window_icon(self.root)
        from .theme import ModernTheme
        self.legacy_theme = ModernTheme(self.root, theme_name="light")
        self.mode = design.apply_appearance(self.settings.get("ui.theme"), self.root, self.legacy_theme)
        self.root.configure(fg_color=C["bg"])
        self._restore_geometry()

        self.toasts = Toasts(self.root)
        self.pending_update: Optional[Path] = None   # installer scaricato, eseguito alla chiusura
        self.update_relaunch = False
        self._update_checking = False
        self.modules: List[LoadedModule] = []
        self.selected: Optional[LoadedModule] = None
        self.pages: Dict[str, Any] = {}
        self.ai_state = "idle"
        self.ollama_available = False  # Ollama locale con un modello di chat (usato se manca llama.cpp)
        self._listeners: Dict[str, List[Callable]] = {}

        self._build_header()
        self._build_statusbar()
        self._build_body()
        self._install_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        try:
            from .dnd import enable_file_drop
            enable_file_drop(self.root, self._files_dropped)
        except Exception:  # noqa: BLE001 - il trascinamento dei file e' facoltativo
            LOG.exception("trascinamento file non disponibile")

        self.refresh_modules(quiet=True)
        self.show_page(self.settings.get("ui.last_tab") if self.settings.get("ui.last_tab") in
                       dict((k, 1) for k, *_ in PAGES) else "home")
        self.root.after(30000, self._watch_system_theme)

    # ------------------------------------------------------------------ eventi
    def on(self, event: str, cb: Callable) -> None:
        """Pagine e dialoghi si iscrivono a eventi: modules, reports, ai, theme."""
        self._listeners.setdefault(event, []).append(cb)

    def emit(self, event: str, *args: Any) -> None:
        for cb in list(self._listeners.get(event, [])):
            try:
                cb(*args)
            except Exception:  # noqa: BLE001
                LOG.exception("listener %s", event)

    def _files_dropped(self, files) -> None:
        """File trascinati sulla finestra: Word/Excel -> nuovo modulo, ZIP -> importa modulo."""
        f = files[0]
        ext = f.suffix.lower()
        if ext in (".docx", ".xlsx"):
            from .dialogs.new_module import NewModuleDialog
            NewModuleDialog(self, initial_file=f)
        elif ext == ".zip":
            self.sidebar.import_module(f)
        else:
            self.toast(t("Trascina un file Word (.docx) o Excel (.xlsx) per creare un modulo, oppure un "
                         "modulo esportato (.zip)."), "warning")

    def toast(self, msg: str, kind: str = "info", action=None, replaces: str = "") -> None:
        self.toasts.show(msg, kind, action=action, replaces=replaces)

    def open_path(self, path: Any) -> bool:
        """Apre file o cartella con il programma di Windows; avvisa se non esiste piu' o non c'e'
        un programma associato (prima il clic non faceva nulla)."""
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        except OSError as exc:
            self.toast(t("Impossibile aprire il file: {e}", e=exc.strerror or exc), "error")
            return False

    # ------------------------------------------------------------------ layout
    def _restore_geometry(self) -> None:
        g = self.db.get_setting("ui.geometry")
        # CustomTkinter moltiplica le misure per lo zoom di Windows, lo schermo e' in pixel veri:
        # al 150% la finestra si apriva piu' grande dello schermo
        dpi = ctk.ScalingTracker.get_window_scaling(self.root) or 1.0
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        room_w, room_h = design.screen_room(self.root)
        design.set_ui_scale(min(design.user_scale(), design.max_ui_scale(self.root)), self.root)
        self.legacy_theme._configure_styles()
        min_w, min_h = (int(min(m * max(1.0, design.user_scale()), room))
                        for m, room in zip(design.MIN_SIZE, (room_w, room_h)))
        ok = False
        if g and "x" in g and "+" in g:
            try:
                size, x, y = g.split("+")[0], int(g.split("+")[1]), int(g.split("+")[2])
                w, h = (int(v) for v in size.split("x"))
                ok = 600 < w <= room_w + 50 and 400 < h <= room_h + 50 and -50 < x < sw - 100 and -50 < y < sh - 100
            except (ValueError, IndexError):
                ok = False
        if ok:  # con il testo ingrandito la finestra cresce: resta comunque tutta sullo schermo
            w, h = max(w, min_w), max(h, min_h)
            left = max(0, min(x, int(sw - w * dpi)))
            top = max(0, min(y, int((room_h - h) * dpi)))
            self.root.geometry(f"{w}x{h}+{left}+{top}")
        else:
            w, h = max(min_w, min(1320, int(room_w * 0.85))), max(min_h, min(860, int(room_h * 0.94)))
            self.root.geometry(f"{w}x{h}+{int(sw - w * dpi) // 2}+{max(0, int(sh - h * dpi) // 3)}")
        if self.db.get_setting("ui.zoomed") == "1":
            self.root.after(10, lambda: self.root.state("zoomed"))
        self.fit_min_size(grow=False)  # la dimensione appena chiesta non e' ancora quella vera

    def fit_min_size(self, grow: bool = True) -> None:
        """Finestra minima proporzionata alla dimensione del testo, senza superare lo schermo."""
        room_w, room_h = design.screen_room(self.root)
        scale = design.user_scale()
        w, h = (int(min(m * max(1.0, scale), room)) for m, room in zip(design.MIN_SIZE, (room_w, room_h)))
        self.root.minsize(w, h)
        if not grow:
            return
        dpi = ctk.ScalingTracker.get_window_scaling(self.root) or 1.0
        try:
            size, x, y = self.root.geometry().split("+", 2)
            cur_w, cur_h = (int(v) for v in size.split("x"))
        except ValueError:
            return
        if (cur_w < w or cur_h < h) and self.root.state() == "normal":
            new_w, new_h = max(cur_w, w), max(cur_h, h)
            left = max(0, min(int(x), int(self.root.winfo_screenwidth() - new_w * dpi)))
            top = max(0, min(int(y), int((room_h - new_h) * dpi)))
            self.root.geometry(f"{new_w}x{new_h}+{left}+{top}")

    def _build_header(self) -> None:
        hdr = ctk.CTkFrame(self.root, fg_color=C["header"], bg_color=C["header"], corner_radius=0, height=64)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        from PIL import Image
        logo = ctk.CTkImage(Image.open(asset_path("logo.png")), size=(38, 38))
        ctk.CTkLabel(hdr, text="", image=logo).pack(side="left", padx=(18, 10))
        titles = ctk.CTkFrame(hdr, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(titles, text="DOCX.AI", font=font("h3"), text_color=C["header_text"]
                     ).pack(anchor="w")
        ctk.CTkLabel(titles, text=t("Compilazione documenti con AI locale · Offline"), font=font("caption"),
                     text_color=C["header_muted"]).pack(anchor="w")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right", padx=14)
        self._theme_btn = ctk.CTkButton(right, text="", width=36, height=34, fg_color="transparent",
                                        hover_color=("#1e293b", "#1e293b"), command=self.cycle_theme,
                                        image=icon(self._theme_icon(), 18, "white"))
        self._theme_btn.pack(side="right", padx=(6, 0))
        ctk.CTkButton(right, text="", width=36, height=34, fg_color="transparent",
                      hover_color=("#1e293b", "#1e293b"), image=icon("circle-help", 18, "white"),
                      command=self.show_help).pack(side="right", padx=(6, 0))
        self._ai_btn = ctk.CTkButton(right, text=t("AI: verifica…"), height=34, corner_radius=17,
                                     fg_color=("#1e293b", "#1e293b"), hover_color=("#334155", "#334155"),
                                     text_color="#ffffff", font=font("small_b"),
                                     image=icon("cpu", 16, "white"), command=self.open_ai_setup)
        self._ai_btn.pack(side="right", padx=(6, 0))
        from .tooltip import bind as tip
        tip(self._ai_btn, t("Stato del motore AI locale. Clic per installare o gestire i componenti."))
        tip(self._theme_btn, t("Tema: chiaro / scuro / come Windows"))

    def _theme_icon(self) -> str:
        pref = self.settings.get("ui.theme")
        return {"light": "sun", "dark": "moon"}.get(pref, "monitor")

    def _build_body(self) -> None:
        self._paned = tk.PanedWindow(self.root, orient="horizontal", sashwidth=6, bd=0,
                                     sashrelief="flat", bg=design.col("border"), showhandle=False)
        self._paned.pack(fill="both", expand=True)
        from .sidebar import Sidebar
        self.sidebar = Sidebar(self._paned, self)
        self.content = ctk.CTkFrame(self._paned, fg_color=C["bg"], corner_radius=0)
        # larghezza salvata entro limiti sensati: chiudendo l'app ridotta a icona (o durante
        # un aggiornamento automatico) veniva salvata una larghezza di 1 px e la barra dei
        # moduli spariva per sempre (alla chiusura successiva si salvava di nuovo 1 px)
        width = int(sidebar_width(self.settings.get("ui.sidebar_width")) * design.user_scale())
        self._paned.add(self.sidebar, minsize=int(SIDEBAR_MIN * design.user_scale()), width=width,
                        stretch="never")
        self._paned.add(self.content, minsize=560, stretch="always")
        if self.settings.get("ui.sidebar_collapsed"):
            self.root.after(20, lambda: self.sidebar.set_collapsed(True))

        top = ctk.CTkFrame(self.content, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(12, 0))
        self.tabbar = TabBar(top, [(k, t(lbl), ic) for k, lbl, ic in PAGES], self._on_tab)
        self.tabbar.pack(fill="x")
        self.page_host = ctk.CTkFrame(self.content, fg_color="transparent")
        self.page_host.pack(fill="both", expand=True, padx=24, pady=(10, 14))

    def _build_statusbar(self) -> None:
        bar = ctk.CTkFrame(self.root, fg_color=C["header"], bg_color=C["header"], corner_radius=0, height=28)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self._status: Dict[str, ctk.CTkLabel] = {}
        for key in ("ai", "module", "today", "last"):
            lbl = ctk.CTkLabel(bar, text="", font=font("caption"), text_color=C["header_muted"])
            lbl.pack(side="left", padx=(14, 6))
            self._status[key] = lbl
            ctk.CTkFrame(bar, width=1, height=14, fg_color=("#334155", "#334155")).pack(side="left")
        ctk.CTkLabel(bar, text=t("Offline · Locale · Privacy first"), font=font("caption"),
                     text_color=("#94a3b8", "#94a3b8")).pack(side="right", padx=14)
        self.on("reports", self.refresh_status)  # "Oggi" restava fermo dopo un'importazione o un'eliminazione

    def refresh_status(self) -> None:
        try:
            self._status["ai"].configure(text=self._ai_btn.cget("text"))
            self._status["module"].configure(
                text=t("Modulo: {name}", name=self.selected.name) if self.selected else t("Nessun modulo"))
            self._status["today"].configure(
                text=t("Oggi: {n}", n=self.db.count_reports_on(time.strftime("%Y-%m-%d"))))
            last = self.db.last_report_timestamp(status="exported")
            self._status["last"].configure(text=t("Ultima esportazione: {ts}", ts=time.strftime(
                "%d/%m/%Y %H:%M", time.localtime(last)) if last else "—"))
        except (tk.TclError, KeyError):
            pass

    # ------------------------------------------------------------------ pagine
    def _page_class(self, key: str):
        from .pages import documents, history, home, module, report, settings
        return {"home": home.HomePage, "report": report.ReportPage, "history": history.HistoryPage,
                "module": module.ModulePage, "documents": documents.DocumentsPage,
                "settings": settings.SettingsPage}[key]

    def page(self, key: str):
        """Pagina (creata al primo utilizzo: avvio piu' rapido)."""
        if key not in self.pages:
            t0 = time.perf_counter()
            self.pages[key] = self._page_class(key)(self.page_host, self)
            LOG.info("Pagina %s costruita in %.0f ms", key, (time.perf_counter() - t0) * 1000)
        return self.pages[key]

    def show_page(self, key: str) -> None:
        self.tabbar.select(key)

    def _on_tab(self, key: str) -> None:
        for k, p in self.pages.items():
            if k != key:
                p.pack_forget()
        pg = self.page(key)
        pg.pack(fill="both", expand=True)
        # le schede preparate in anticipo sono state messe sotto lo sfondo del contenitore:
        # senza riportarle in primo piano si apriva una scheda vuota
        pg.lift()
        if hasattr(pg, "on_show"):
            pg.on_show()
        self.settings.set("ui.last_tab", key)

    # ------------------------------------------------------------------ moduli
    def refresh_modules(self, *, quiet: bool = False) -> None:
        try:
            self.modules = self.mm.list_modules()
        except Exception as exc:  # noqa: BLE001
            self.toast(t("Errore caricamento moduli: {e}", e=exc), "error")
            self.modules = []
        if self.selected is not None:
            self.selected = next((m for m in self.modules if m.slug == self.selected.slug), None)
        if self.selected is None and self.modules:
            last = self.db.get_setting("ui.last_module")
            self.selected = next((m for m in self.modules if m.slug == last), self.modules[0])
        self.emit("modules")
        self.refresh_status()
        if not quiet:
            self.toast(t("Caricati {n} moduli.", n=len(self.modules)), "info")

    def select_module(self, slug: str) -> None:
        mod = next((m for m in self.modules if m.slug == slug), None)
        if mod is None:
            return
        self.selected = mod
        self.db.set_setting("ui.last_module", slug)
        self.emit("module_selected", mod)
        self.refresh_status()

    def require_module(self) -> Optional[LoadedModule]:
        if self.selected is None:
            self.toast(t("Seleziona o crea prima un modulo nella barra laterale."), "warning")
        return self.selected

    # ------------------------------------------------------------------ AI
    def set_ai_state(self, state: str, text: Optional[str] = None) -> None:
        self.ai_state = state
        colors = {"idle": ("#1e293b", "#1e293b"), "ok": ("#065f46", "#065f46"),
                  "busy": ("#92400e", "#92400e"), "error": ("#7f1d1d", "#7f1d1d")}
        self._ai_btn.configure(fg_color=colors.get(state, colors["idle"]),
                               text=text or self._ai_btn.cget("text"))
        self.refresh_status()

    def refresh_ai(self) -> None:
        if self.ai_state == "busy":
            return
        st = self.config.ai_components_status()
        ready = st["runtime_ok"] and (st["model_ok"] or st["fallback_ok"])
        if self.ai.is_running:  # anche con un Ollama locale rilevato senza componenti installati
            self.set_ai_state("ok", t("AI attiva"))
        elif not ready and self.ollama_available:
            self.set_ai_state("idle", t("AI pronta (Ollama)"))
        elif not ready:
            self.set_ai_state("error", t("AI non installata"))
        else:
            self.set_ai_state("idle", t("AI pronta"))
        self.emit("ai")

    def open_ai_setup(self, auto_model: Optional[str] = None) -> None:
        from .ai_setup_dialog import AISetupDialog
        AISetupDialog(self.root, self.config, on_installed=self._on_ai_installed, auto_model=auto_model)

    def _suggest_better_model(self) -> None:
        """Una volta sola: se il PC regge il modello 4B ma e' installato solo uno piu'
        piccolo (risposte meno precise), propone di installarlo."""
        try:
            from ..llm import hardware
            if self.db.get_setting("ai.better_model_hint2") or self.config.llm_profile == "compatibility":
                return
            hw = hardware.detect()
            rec = hw.recommended_model()
            from ..llm.ai_installer import MODELS
            installed = [p.name for p in self.config.installed_chat_models()]
            if not installed:
                return
            order = list(MODELS)
            best = installed[0]
            # consigliato non installato e piu' capace, oppure stesso livello ma il modello
            # installato e' una versione superata (es. 1.7B Q8 -> 1.7B Q4, piu' veloce)
            better = (rec not in installed and best in MODELS
                      and (order.index(rec) < order.index(best) or MODELS[best].get("hidden")))
            # scheda video dedicata ma runtime GPU assente: l'AI gira sulla CPU, molto piu' lenta
            no_gpu = (hw.gpu_accel and self.settings.get("ai.gpu") != "off"
                      and not (self.config.resolve_ai_path("runtime/llama-vulkan") / "llama-server.exe").is_file())
            if not (better or no_gpu):
                return
            self.db.set_setting("ai.better_model_hint2", "1")
            if better:
                msg = t("È disponibile un modello AI più adatto a questo PC: {m}.",
                        m=MODELS[rec]["label"].split(" (")[0])
            else:
                msg = t("Questo PC ha una scheda video adatta: installa l'accelerazione GPU per un'AI molto più veloce.")
            self.toast(msg, "info", action=(t("Gestisci componenti AI"), self.open_ai_setup))
        except Exception:  # noqa: BLE001
            LOG.debug("suggerimento modello non mostrato", exc_info=True)

    def _installer_ai_request(self) -> Optional[str]:
        """Modello scelto nell'installer (file ai_request.json nella cartella locale dell'app)."""
        import json
        from ..datadir import local_app_dir
        req = local_app_dir() / "ai_request.json"
        if not req.is_file():
            return None
        try:
            model = json.loads(req.read_text(encoding="utf-8")).get("model")
        except (OSError, ValueError):
            model = None
        try:
            req.unlink()
        except OSError:
            pass
        st = self.config.ai_components_status()
        return None if st["runtime_ok"] and (st["model_ok"] or st["fallback_ok"]) else model

    def _on_ai_installed(self) -> None:
        threading.Thread(target=self.ai.reset, daemon=True).start()
        self.refresh_ai()
        self.toast(t("Componenti AI installati: l'AI locale è pronta."), "success")

    # ------------------------------------------------------------------ tema
    def cycle_theme(self) -> None:
        order = ["system", "light", "dark"]
        cur = self.settings.get("ui.theme")
        nxt = order[(order.index(cur) + 1) % 3] if cur in order else "system"
        self.set_theme(nxt)
        labels = {"system": t("come Windows"), "light": t("chiaro"), "dark": t("scuro")}
        self.toast(t("Tema: {name}", name=labels[nxt]), "info")

    def set_theme(self, pref: str) -> None:
        self.settings.set("ui.theme", pref)
        self.mode = design.apply_appearance(pref, self.root, self.legacy_theme)
        self._theme_btn.configure(image=icon(self._theme_icon(), 18, "white"))
        self._paned.configure(bg=design.col("border"))
        self.tabbar.refresh_colors()
        self.emit("theme", self.mode)

    def _watch_system_theme(self) -> None:
        """Con il tema "come Windows" segue i cambi di Windows anche ad app aperta."""
        if self.settings.get("ui.theme") == "system":
            eff = design.effective_mode()
            if eff != self.mode:
                self.set_theme("system")
        self.root.after(30000, self._watch_system_theme)

    # ------------------------------------------------------------------ varie
    def show_help(self):
        from .dialogs.guide import GuideDialog
        return GuideDialog(self.root, self)

    def _install_shortcuts(self) -> None:
        def bind(seq: str, action: Callable[[], Any]) -> None:
            def run(event: Any) -> Any:
                return action() if self._shortcuts_allowed(event) else None
            self.root.bind_all(seq, run)
            key = seq[1:-1].rsplit("-", 1)
            if len(key[-1]) == 1 and key[-1].isalpha():  # anche con Bloc Maiusc attivo
                self.root.bind_all(f"<{key[0]}-{key[-1].upper()}>", run)

        bind("<Control-n>", lambda: self.sidebar.new_module())
        bind("<Control-e>", lambda: (self.show_page("report"), self.page("report").generate()))
        bind("<Control-f>", lambda: (self.show_page("history"), self.page("history").focus_search()))
        bind("<Control-comma>", lambda: self.show_page("settings"))
        bind("<Control-b>", lambda: self.sidebar.set_collapsed(not self.sidebar.collapsed))
        bind("<F5>", lambda: self.refresh_modules())
        bind("<F1>", lambda: self.show_help())
        bind("<Control-Tab>", lambda: self._cycle(1))
        bind("<Control-Shift-Tab>", lambda: self._cycle(-1))
        for i, (key, *_r) in enumerate(PAGES, 1):
            bind(f"<Control-Key-{i}>", lambda k=key: self.show_page(k))

    def _shortcuts_allowed(self, event: Any) -> bool:
        """Le scorciatoie valgono solo nella finestra principale: con un dialogo aperto
        cambiavano scheda o aprivano altre finestre (inutilizzabili) sotto di esso."""
        try:
            if event.widget.winfo_toplevel() is not self.root:
                return False
            grab = self.root.grab_current()
            return grab is None or grab.winfo_toplevel() is self.root
        except (tk.TclError, AttributeError, KeyError):
            return False

    def _cycle(self, step: int) -> str:
        keys = [k for k, *_ in PAGES]
        cur = self.tabbar.current or "home"
        self.show_page(keys[(keys.index(cur) + step) % len(keys)])
        return "break"

    def _after_start(self) -> None:
        elapsed = time.perf_counter() - (self.app.started_at or time.perf_counter())
        LOG.info("Avvio completato in %.2f s (finestra pronta)", elapsed)
        if self.app.restore_message:
            messagebox.showinfo(t("Ripristino backup"), self.app.restore_message, parent=self.root)
        self.refresh_ai()
        if self.db.get_setting("first_run_done") is None:
            from .first_run_wizard import FirstRunWizard
            lang_before = self.settings.get("ui.lang")
            wiz = FirstRunWizard(self.root, default_workspace=self.config.data_root, config=self.config,
                                 db=self.db)
            if not wiz.run():
                return
            # applica davvero le scelte della procedura guidata (lingua, cartella dati)
            needs_restart = self.settings.get("ui.lang") != lang_before
            chosen = Path(wiz.workspace.get().strip() or self.config.data_root).expanduser()
            if chosen.name.lower() == "workspace":
                chosen = chosen.parent
            if chosen.resolve() != self.config.data_root.resolve() and self._move_first_run_data_dir(chosen):
                needs_restart = True
            if needs_restart:
                self.restart()
                return
        requested = self._installer_ai_request()
        if requested:
            self.root.after(300, lambda: self.open_ai_setup(auto_model=requested))
        elif not self.settings.get("ui.tour_done"):
            self.root.after(600, self.start_tour)
        st = self.config.ai_components_status()
        if st["runtime_ok"] and (st["model_ok"] or st["fallback_ok"]) and self.settings.get("ai.preload"):
            self.set_ai_state("busy", t("AI: avvio…"))

            def _preload():
                try:
                    self.ai.pipeline()
                finally:
                    self.root.after(0, lambda: (setattr(self, "ai_state", "idle"), self.refresh_ai()))
            threading.Thread(target=_preload, daemon=True, name="ai-preload").start()
        if not requested:
            self.root.after(5000, self._suggest_better_model)
        self.app.start_background_tasks()
        if self.settings.get("updates.auto"):
            self.root.after(8000, self.check_updates)
        if not (st["runtime_ok"] and (st["model_ok"] or st["fallback_ok"])):
            threading.Thread(target=self._probe_ollama, daemon=True, name="ollama-probe").start()
        self.root.after(60000, self._poll_ai)
        self.root.after(2500, self._prebuild_pages)

    def _prebuild_pages(self, keys: Optional[List[str]] = None) -> None:
        """Prepara le schede non ancora aperte, una alla volta e nascoste sotto quella
        visibile: il primo disegno dei widget arrotondati di CustomTkinter costava fino a
        2 secondi al primo clic su una scheda (Impostazioni, Modulo...)."""
        if keys is None:
            keys = [k for k, _l, _i in PAGES if k not in self.pages]
        while keys and keys[0] in self.pages:
            keys.pop(0)
        if not keys:
            return
        key = keys.pop(0)
        try:
            pg = self.page(key)
            if not pg.winfo_ismapped():
                pg.place(in_=self.page_host, x=0, y=0, relwidth=1, relheight=1)
                pg.lower()
                self.root.update_idletasks()
                pg.place_forget()
        except tk.TclError:
            return  # finestra chiusa nel frattempo
        except Exception:  # noqa: BLE001 - solo un'ottimizzazione
            LOG.exception("Preparazione della scheda %s", key)
        self.root.after(250, lambda: self._prebuild_pages(keys))

    def _probe_ollama(self) -> None:
        """Senza componenti AI installati l'app usa un Ollama locale, se c'e': lo segnala
        subito invece di mostrare "AI non installata" fino alla prima compilazione."""
        try:
            from ..llm.ollama_backend import OllamaBackend, OllamaBackendOptions
            eff = self.config.llm_effective or {}
            srv = OllamaBackend(OllamaBackendOptions(url=str(eff.get("ollama_url", "http://127.0.0.1:11434"))))
            found = srv.health_check(timeout=1.5) and any("embed" not in m.lower() for m in srv.list_models())
        except Exception:  # noqa: BLE001
            found = False
        if found:
            self.root.after(0, lambda: (setattr(self, "ollama_available", True), self.refresh_ai()))

    def _move_first_run_data_dir(self, chosen: Path) -> bool:
        """Cartella dati scelta nella procedura guidata. Una cartella gia' piena di altri
        file riceve una sottocartella DOCX.AI; lingua e "procedura completata" vengono
        scritte anche nel nuovo database, altrimenti dopo il riavvio la procedura
        ripartirebbe da capo (e in italiano)."""
        from ..datadir import DB_NAME, set_configured_data_dir
        from ..db import Database
        try:
            if chosen.is_dir() and any(chosen.iterdir()) and not (chosen / DB_NAME).exists():
                chosen = chosen / "DOCX.AI"
            new_db = Database(chosen / DB_NAME)
            try:
                for key in ("ui.lang", "first_run_done", "ui.tour_done"):
                    val = self.db.get_setting(key)
                    if val is not None and new_db.get_setting(key) is None:
                        new_db.set_setting(key, val)
            finally:
                new_db.close()
        except Exception as exc:  # noqa: BLE001
            LOG.warning("Cartella dati %s non utilizzabile: %s", chosen, exc)
            messagebox.showerror(t("Cartella dati"), t("Impossibile usare la cartella scelta: {e}", e=exc),
                                 parent=self.root)
            return False
        set_configured_data_dir(chosen)
        return True

    def _poll_ai(self) -> None:
        self.refresh_ai()  # riflette lo spegnimento per inattivita'
        self.root.after(60000, self._poll_ai)

    # ------------------------------------------------------------------ aggiornamenti
    def check_updates(self, manual: bool = False) -> None:
        """Controlla GitHub in background; nella versione installata scarica anche l'aggiornamento."""
        from ..services import updater
        if self._update_checking or self.pending_update or (updater.disabled_by_policy() and not manual):
            if manual and self.pending_update:
                self._notify_update_ready()
            return
        self._update_checking = True
        self_install = updater.can_self_install(self.config.app_root)

        def ui(fn: Callable[[], None]) -> None:
            try:
                self.root.after(0, fn)
            except (tk.TclError, RuntimeError):
                pass

        def work() -> None:
            try:
                updater.cleanup()
                info = updater.check()
                if info is None:
                    if manual:
                        ui(lambda: self.toast(t("DOCX.AI è aggiornato all'ultima versione."), "success"))
                    return
                if not self_install or not info.asset_url:
                    ui(lambda: self.toasts.show(
                        t("È disponibile DOCX.AI {v}.", v=info.version), "info",
                        action=(t("Scarica"), lambda: self._open_url(info.page_url)), duration_ms=15000))
                    return
                path = updater.download(info)

                def ready() -> None:
                    self.pending_update = path
                    self._notify_update_ready(info.version)
                ui(ready)
            except Exception as exc:  # noqa: BLE001 - l'aggiornamento non deve disturbare il lavoro
                LOG.warning("Aggiornamento non riuscito: %s", exc)
                if manual:
                    ui(lambda e=exc: self.toast(t("Aggiornamento non riuscito: {e}", e=e), "error"))
            finally:
                self._update_checking = False
        threading.Thread(target=work, daemon=True, name="updater").start()

    def _notify_update_ready(self, version: str = "") -> None:
        self.emit("update")
        self.toasts.show(t("Aggiornamento {v} pronto: verrà installato alla chiusura di DOCX.AI.", v=version),
                         "success", action=(t("Riavvia e aggiorna"), self.apply_update), duration_ms=15000)

    def apply_update(self) -> None:
        if self.pending_update is None:
            return
        self.update_relaunch = True
        self.close()
        try:
            alive = bool(self.root.winfo_exists())
        except tk.TclError:
            alive = False
        if alive:  # chiusura annullata dall'utente
            self.update_relaunch = False

    @staticmethod
    def _open_url(url: str) -> None:
        import webbrowser
        webbrowser.open(url)

    def start_tour(self) -> None:
        from .tour import Tour
        Tour(self).start()

    def show(self) -> None:
        # Le attivita' di avvio (procedura guidata modale, tour, precaricamento AI)
        # partono solo a mainloop avviato: CTk.mainloop() nasconde e rimostra la
        # finestra per colorare la titlebar e una finestra modale aperta in quel
        # momento resterebbe invisibile.
        self.root.after(0, lambda: self.root.after(400, self._after_start))
        self.root.mainloop()

    def restart(self) -> None:
        """Riavvia l'applicazione (dopo lingua, cartella dati o ripristino backup)."""
        self._restart = True
        self.close(force=True)

    def relaunch_command(self) -> List[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable]
        return [sys.executable, "-m", "docx_ai.main"]

    def close(self, force: bool = False) -> None:
        busy = any(getattr(p, "busy", False) for p in self.pages.values())
        if busy and not force and not messagebox.askyesno(
                t("Elaborazione in corso"),
                t("Un'elaborazione AI è in corso. Chiudere comunque? Il lavoro non salvato andrà perso."),
                parent=self.root):
            return
        try:
            zoomed = self.root.state() == "zoomed"
            self.db.set_setting("ui.zoomed", "1" if zoomed else "0")
            if not zoomed:
                self.db.set_setting("ui.geometry", self.root.geometry())
            current = int(self.sidebar.winfo_width() / design.user_scale())
            if not self.sidebar.collapsed and current >= SIDEBAR_MIN:  # finestra ridotta a icona: 1 px
                self.settings.set("ui.sidebar_width", sidebar_width(current))
            self.settings.set("ui.sidebar_collapsed", self.sidebar.collapsed)
        except Exception:  # noqa: BLE001
            pass
        self.root.destroy()
