import io
import os
import re
import sys
import copy
import time
import json
import queue
import logging
import msvcrt
import atexit
import threading
import tkinter as tk
import ctypes
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from datetime import datetime

import keyboard
import pyautogui
import pyperclip
from google import genai
from google.genai import types

# =========================================================
# PERCORSI
# =========================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Assicura che la directory di lavoro corrente sia SEMPRE la cartella dello script
# (fondamentale quando avviato da Gestione attività, Task Scheduler o System32)
os.chdir(SCRIPT_DIR)

LOG_DIR = os.path.join(SCRIPT_DIR, "logs")
SCREENSHOT_DIR = os.path.join(SCRIPT_DIR, "screenshots")
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
LOCK_FILE = os.path.join(SCRIPT_DIR, ".gemini_snip.lock")

os.makedirs(LOG_DIR, exist_ok=True)

# =========================================================
# CONFIG DEFAULT
# =========================================================
PROMPT_DEFAULT = (
    "Analizza attentamente questa richiesta/immagine e fornisci la soluzione completa e corretta.\n"
    "Segui rigorosamente queste regole in base al tipo di domanda:\n"
    "1. DOMANDA A SCELTA MULTIPLA (con opzioni A, B, C, D... oppure con pallini/caselle senza lettere, "
    "nel qual caso assegna A alla prima opzione in alto/sinistra, B alla seconda, C alla terza, D alla quarta, ecc.): "
    "rispondi SEMPRE indicando SIA la lettera SIA il valore/testo completo dell'opzione corretta nel formato "
    "LETTERA) VALORE (esempio: A) 25 oppure C) Parigi). Non rispondere MAI solo con la lettera o solo col valore.\n"
    "2. ESERCIZIO DI CODICE / PROGRAMMAZIONE (es. Python, gturtle, TigerJython, SQL, Java, C, ecc.): "
    "fornisci SEMPRE l'INTERO codice completo e funzionante dall'inizio alla fine (includendo tutti gli import necessari "
    "es. from gturtle import *, tutto il codice già presente nell'editor da conservare, le funzioni completate e "
    "le istruzioni principali/chiamate finali), pronto per essere incollato ed eseguito direttamente. "
    "NON omettere nessuna parte del programma, NON lasciare codice commentato per esempio e NON racchiudere il codice in blocchi ```.\n"
    "3. DOMANDA APERTA, CALCOLO O PIÙ CAMPI DA COMPILARE: "
    "fornisci la risposta COMPLETA e integrale con tutti i valori o passaggi richiesti su una sola riga separati da ' | ' "
    "(esempio: alpha = 56.31 | a = 16.39 | c = 15.11), senza andare a capo e senza troncamenti.\n"
    "Non aggiungere introduzioni, saluti o spiegazioni non richieste."
)

CONFIG_DEFAULT = {
    "gemini_keys": [],
    "modello_principale": "gemini-3.1-pro-preview",
    "modelli_fallback": [
        "gemini-3.8-flash",
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
    ],
    "abilita_riquadro": True,
    "auto_mostra_su_risposta": False,
    "hotkey_screenshot": "alt+q",
    "hotkey_testo": "alt+w",
    "hotkey_screenshot_solo_riquadro": "alt+a",
    "hotkey_testo_solo_riquadro": "alt+e",
    "hotkey_mostra_riquadro": "alt+s",
    "tasto_uscita": "f12",
    "riquadro": {
        "abilitato": True,
        "trasparenza": 0.85,
        "larghezza_max": 280,
        "posizione_x": 25,
        "posizione_y": 25,
        "auto_nascondi_sec": 5,
        "colore_sfondo": "#111113",
        "colore_testo": "#f4f4f5",
        "colore_bordo": "#27272a",
        "font_family": "Consolas",
        "font_size": 11,
    },
    "http_timeout_sec": 15,
    "cooldown_429_sec": 60,
    "salva_screenshot": False,
    "livello_log": "DEBUG",
    "prompt": PROMPT_DEFAULT,
}

def carica_config():
    cfg = copy.deepcopy(CONFIG_DEFAULT)
    loaded = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded_raw = json.load(f)
                if isinstance(loaded_raw, dict):
                    loaded = loaded_raw
                    for k, v in loaded.items():
                        if k == "riquadro":
                            if isinstance(v, dict):
                                cfg["riquadro"] = {**CONFIG_DEFAULT["riquadro"], **v}
                        else:
                            cfg[k] = v
        except Exception as e:
            if sys.stdout is not None:
                print(f"[!] Errore leggendo config.json: {e}")

    # normalizza i modelli così il resto del codice non deve ricontrollare i tipi
    if not isinstance(cfg.get("modello_principale"), str) or not cfg["modello_principale"].strip():
        cfg["modello_principale"] = CONFIG_DEFAULT["modello_principale"]
    else:
        cfg["modello_principale"] = cfg["modello_principale"].strip()

    fallbacks_raw = cfg.get("modelli_fallback")
    if isinstance(fallbacks_raw, list):
        cfg["modelli_fallback"] = [m.strip() for m in fallbacks_raw if isinstance(m, str) and m.strip()]
    else:
        cfg["modelli_fallback"] = list(CONFIG_DEFAULT["modelli_fallback"])

    # Retrocompatibilità per vecchia chiave 'hotkey'
    if "hotkey" in cfg and "hotkey_screenshot" not in loaded:
        cfg["hotkey_screenshot"] = cfg["hotkey"]
    return cfg

CONFIG = carica_config()

# =========================================================
# LOGGING
# =========================================================
class FlushRotatingFileHandler(RotatingFileHandler):
    def emit(self, record):
        super().emit(record)
        self.flush()

def setup_logging():
    log_filename = f"gemini_snip_{datetime.now().strftime('%Y-%m-%d')}.log"
    log_path = os.path.join(LOG_DIR, log_filename)
    livello = getattr(logging, str(CONFIG.get("livello_log", "DEBUG")).upper(), logging.DEBUG)

    logger = logging.getLogger("gemini_snip")
    logger.setLevel(livello)
    logger.handlers.clear()
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    fh = FlushRotatingFileHandler(log_path, maxBytes=5*1024*1024, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        ch = logging.StreamHandler(sys.stdout)
        ch.setFormatter(fmt)
        logger.addHandler(ch)
    return logger, log_path

log, LOG_PATH = setup_logging()

# =========================================================
# LOCK SINGOLA ISTANZA
# =========================================================
_lock_handle = None

def acquire_single_instance_lock():
    global _lock_handle
    for _ in range(5):
        try:
            _lock_handle = open(LOCK_FILE, "a+")
            _lock_handle.seek(0)
            msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
            _lock_handle.seek(0)
            _lock_handle.truncate()
            _lock_handle.write(str(os.getpid()))
            _lock_handle.flush()
            return True
        except OSError:
            if _lock_handle:
                try:
                    _lock_handle.close()
                except Exception:
                    pass
                _lock_handle = None
            time.sleep(0.3)
    return False

def release_single_instance_lock():
    global _lock_handle
    if _lock_handle:
        try:
            _lock_handle.seek(0)
            msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
            _lock_handle.close()
        except Exception:
            pass
        _lock_handle = None

atexit.register(release_single_instance_lock)

# =========================================================
# ROTATORE CHIAVI GEMINI
# =========================================================
class GeminiKeyRotator:
    def __init__(self, keys, timeout_ms, cooldown_sec):
        if not isinstance(keys, list):
            keys = []
        self.keys = [k.strip() for k in keys if isinstance(k, str) and k.strip()]
        self.cooldown_sec = float(cooldown_sec)
        self.clients = [
            genai.Client(api_key=k, http_options=types.HttpOptions(timeout=timeout_ms))
            for k in self.keys
        ]
        self.cooldown_until = {}
        self.lock = threading.Lock()
        self.current = 0

    def get_available_client(self, model=None, exclude_indices=None):
        with self.lock:
            now = time.time()
            n = len(self.keys)
            if n == 0:
                return None, None
            if model and self.cooldown_until.get((None, model), 0.0) > now:
                return None, None
            excluded = exclude_indices or set()
            for offset in range(n):
                i = (self.current + offset) % n
                if i in excluded:
                    continue
                cd_key = (i, model)
                cd_global = (i, None)
                if self.cooldown_until.get(cd_key, 0.0) <= now and self.cooldown_until.get(cd_global, 0.0) <= now:
                    self.current = (i + 1) % n
                    return i, self.clients[i]
            return None, None

    def is_model_in_cooldown(self, model):
        with self.lock:
            return self.cooldown_until.get((None, model), 0.0) > time.time()

    def mark_cooldown(self, index, model=None, sec=None):
        with self.lock:
            durata = self.cooldown_sec if sec is None else float(sec)
            self.cooldown_until[(index, model)] = time.time() + durata
            if index is not None and self.keys:
                self.current = (index + 1) % len(self.keys)

    def masked_key(self, index):
        k = self.keys[index]
        return f"...{k[-6:]}" if len(k) > 6 else "..."

timeout_sec = max(10.0, float(CONFIG.get("http_timeout_sec", 25)))
timeout_ms = int(timeout_sec * 1000)
rotator = GeminiKeyRotator(
    CONFIG.get("gemini_keys") or [],
    timeout_ms=timeout_ms,
    cooldown_sec=CONFIG.get("cooldown_429_sec", 60)
)

if not rotator.keys:
    log.critical("Nessuna chiave Gemini valida in config.json.")
    sys.exit(1)

# thinking basso per evitare timeout lunghi sui modelli Gemini 3
gen_config = types.GenerateContentConfig(
    max_output_tokens=8192,
    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
)

_processing_lock = threading.Lock()

# =========================================================
# HELPER E PULIZIA RISPOSTA
# =========================================================
def is_429(e): m = str(e).upper(); return "429" in m or "RESOURCE_EXHAUSTED" in m
def is_404(e): m = str(e).upper(); return "404" in m or "NOT_FOUND" in m
def is_503(e): m = str(e).upper(); return "503" in m or "UNAVAILABLE" in m
def is_504(e): m = str(e).upper(); return "504" in m or "DEADLINE_EXCEEDED" in m or "TIMED OUT" in m or "TIMEOUT" in m
def is_auth_error(e): m = str(e).upper(); return "401" in m or "403" in m or "API_KEY_INVALID" in m or "PERMISSION_DENIED" in m

_CODE_FENCE_RE = re.compile(r"^\s*```[a-zA-Z0-9_+-]*\s*\r?\n([\s\S]*?)\r?\n?```\s*$")
_SINGLE_CHOICE_RE = re.compile(r"^[\(\[\*`_]*([a-fA-F])[\)\]\.\:\*`_]*$")
_MC_WITH_VAL_RE = re.compile(r"^[\(\[\*`_]*([a-fA-F])[\)\]\.\:\-][\)\]\*`_]*\s+(.+)$")
_CODE_INDICATORS_RE = re.compile(
    r"(^\s*(def |class |import |from |for |while |if |elif |else\s*:|return\b|repeat\s+\d+|makeTurtle|hideTurtle|#include|SELECT\b|UPDATE\b|INSERT\b|CREATE\b|public\s+|private\s+|function\s+))|"
    r"(\b(setPenColor|forward|backward|right|left|penUp|penDown|randint)\s*\()|"
    r"(:\s*\r?\n\s{2,})",
    re.MULTILINE
)

def is_code_response(s):
    if _CODE_INDICATORS_RE.search(s):
        return True
    lines = [ln for ln in s.splitlines() if ln.strip()]
    if len(lines) >= 3 and any(ln.startswith(("    ", "\t")) for ln in lines):
        return True
    return False

def rimuovi_code_fences(s):
    s = s.strip()
    m = _CODE_FENCE_RE.match(s)
    if m:
        return m.group(1).strip()
    if s.startswith("```"):
        first_nl = s.find("\n")
        if first_nl != -1:
            s = s[first_nl + 1:]
        else:
            s = s[3:]
    if s.endswith("```"):
        s = s[:-3]
    s = s.strip()
    if len(s) >= 2 and s.startswith("`") and s.endswith("`") and "`" not in s[1:-1]:
        s = s[1:-1].strip()
    return s

def pulisci_risposta(s):
    if not s:
        return ""
    cleaned = rimuovi_code_fences(s)
    if not cleaned:
        return ""

    # Se non è codice ma ha più righe, uniscile con ' | ' così incollando in un
    # campo a riga singola viene incollata TUTTA la risposta senza tagli
    if "\n" in cleaned and not is_code_response(cleaned):
        lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
        cleaned = " | ".join(lines)

    # Caso singola lettera: "c." -> "C"
    m_single = _SINGLE_CHOICE_RE.match(cleaned)
    if m_single:
        return m_single.group(1).upper()

    # Caso scelta multipla con valore: "a) 25" o "A. 25" -> "A) 25"
    if "\n" not in cleaned and len(cleaned) <= 150:
        m_mc = _MC_WITH_VAL_RE.match(cleaned)
        if m_mc:
            letter = m_mc.group(1).upper()
            val = m_mc.group(2).strip()
            if not re.search(r"(?:^|\s|\|)[b-fB-F][\)\.\:]\s", val):
                return f"{letter}) {val}"

    return cleaned

# =========================================================
# CLASSIFICAZIONE TIPO RISPOSTA (ROUTING INTELLIGENTE)
# =========================================================
TIPO_SELEZIONE = "SELEZIONE"
TIPO_CODICE = "CODICE"
TIPO_TESTO_INPUT = "TESTO_INPUT"

def classifica_tipo_risposta(s):
    """
    Riconosce se la risposta è:
    - SELEZIONE: domanda a scelta multipla, opzioni (A, B, C...), Vero/Falso -> va mostrata nel riquadro
    - CODICE: esercizio di programmazione -> va incollata, nessun riquadro
    - TESTO_INPUT: campo di testo da compilare, calcolo numerico aperto -> va incollata, nessun riquadro
    """
    if not s or not s.strip():
        return TIPO_TESTO_INPUT
    s_clean = s.strip()

    if is_code_response(s_clean):
        return TIPO_CODICE

    if _SINGLE_CHOICE_RE.match(s_clean):
        return TIPO_SELEZIONE

    if _MC_WITH_VAL_RE.match(s_clean):
        return TIPO_SELEZIONE

    if re.match(r"^[\(\[\*`_]*[a-fA-F1-9][\)\].:\-]\s*", s_clean):
        return TIPO_SELEZIONE

    if re.match(r"^(vero|falso|true|false|s[iì]|no)\b", s_clean, re.IGNORECASE):
        return TIPO_SELEZIONE

    return TIPO_TESTO_INPUT

# =========================================================
# CHIAMATA A GEMINI (SUPPORTO IMMAGINE E TESTO)
# =========================================================
def prepara_contents(dati):
    prompt = CONFIG.get("prompt", PROMPT_DEFAULT)
    if isinstance(dati, (bytes, bytearray)):
        img_bytes = bytes(dati)
        mime = "image/png" if img_bytes.startswith(b"\x89PNG") else "image/jpeg"
        return [
            types.Part.from_bytes(data=img_bytes, mime_type=mime),
            prompt
        ]
    elif isinstance(dati, str):
        return [
            prompt,
            f"DOMANDA / TESTO DA RISOLVERE:\n{dati}"
        ]
    return [prompt, str(dati)]

def chiedi_a_gemini(modello, contents, metti_in_cooldown_modello=True):
    tried_keys = set()

    for _ in range(len(rotator.keys)):
        idx, client = rotator.get_available_client(model=modello, exclude_indices=tried_keys)
        if client is None:
            if not tried_keys:
                log.debug(f"Modello {modello} in cooldown, salto")
            break
        tried_keys.add(idx)

        t0 = time.time()
        try:
            log.info(f"Interrogo {modello} (chiave #{idx+1} {rotator.masked_key(idx)})...")
            resp = client.models.generate_content(
                model=modello,
                contents=contents,
                config=gen_config
            )
            durata = time.time() - t0
            text = getattr(resp, "text", None)
            if text and text.strip():
                cleaned = pulisci_risposta(text)
                log.info(f"OK: Risposta ricevuta da {modello} in {durata:.2f}s ({len(cleaned)} char)")
                return cleaned
            log.warning(f"{modello} #{idx+1}: risposta vuota in {durata:.2f}s")
        except Exception as e:
            durata = time.time() - t0
            if is_429(e):
                # se sul piano gratuito la quota è 0, evito di riprovarlo ogni minuto
                durata_cd = 86400 if "LIMIT: 0" in str(e).upper() else None
                log.warning(f"429 su {modello} #{idx+1}: limite richieste raggiunto, provo altra chiave")
                rotator.mark_cooldown(idx, model=modello, sec=durata_cd)
                continue
            if is_auth_error(e):
                log.warning(f"Errore chiave su {modello} #{idx+1}: provo altra chiave")
                # se la chiave è proprio invalida evito di riprovarla ogni minuto
                durata_cd = 86400 if "API_KEY_INVALID" in str(e).upper() else None
                rotator.mark_cooldown(idx, model=None, sec=durata_cd)
                continue
            if is_503(e):
                log.warning(f"503 su {modello} #{idx+1} in {durata:.1f}s: modello temporaneamente sovraccarico")
                if metti_in_cooldown_modello:
                    rotator.mark_cooldown(None, model=modello, sec=180)
                return None
            if is_504(e):
                log.warning(f"Timeout su {modello} #{idx+1} dopo {durata:.1f}s")
                if metti_in_cooldown_modello:
                    rotator.mark_cooldown(None, model=modello, sec=180)
                return None
            if is_404(e):
                log.error(f"{modello} 404 non trovato")
                rotator.mark_cooldown(None, model=modello, sec=86400)
                return None
            log.error(f"{modello} #{idx+1} errore: {str(e)[:150]}")
            return None

    return None

def chiedi_al_modello_migliore(dati):
    contents = prepara_contents(dati)
    principale = CONFIG["modello_principale"]
    catena_modelli = [principale] + [m for m in CONFIG["modelli_fallback"] if m != principale]
    ultimo_idx = len(catena_modelli) - 1

    for i, modello in enumerate(catena_modelli):
        if i < ultimo_idx and rotator.is_model_in_cooldown(modello):
            log.debug(f"Salto {modello}: in cooldown temporaneo")
            continue
        if i > 0:
            log.warning(f"Fallback su modello successivo: {modello}")
        risposta = chiedi_a_gemini(modello, contents, metti_in_cooldown_modello=(i < ultimo_idx))
        if risposta:
            return risposta

    log.error("Nessuna risposta disponibile da nessun modello.")
    return None

# =========================================================
# RIQUADRO INVISIBILE ULTRA-COMPATTO / STEALTH BADGE
# =========================================================
class OverlayWindow:
    def __init__(self, root, config):
        self.root = root
        self.cfg = config.get("riquadro", {})
        self.opacity = float(self.cfg.get("trasparenza", 0.85))
        self.max_width = int(self.cfg.get("larghezza_max", 280))
        self.pos_x = int(self.cfg.get("posizione_x", 25))
        self.pos_y = int(self.cfg.get("posizione_y", 25))
        self.auto_hide_sec = float(self.cfg.get("auto_nascondi_sec", 5))

        self.bg_color = self.cfg.get("colore_sfondo", "#111113")
        self.fg_color = self.cfg.get("colore_testo", "#f4f4f5")
        self.border_color = self.cfg.get("colore_bordo", "#27272a")
        self.font_family = self.cfg.get("font_family", "Consolas")
        self.font_size = int(self.cfg.get("font_size", 11))

        self.visible = False
        self._hide_timer = None
        self._drag_start_x = 0
        self._drag_start_y = 0
        self._has_dragged = False
        self._last_content = "Pronto"
        # coda per chiamate da thread esterni senza toccare Tkinter direttamente
        self._ui_queue = queue.SimpleQueue()

        self._build_ui()
        self._poll_ui_queue()

    def _build_ui(self):
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", self.opacity)
        self.root.configure(bg=self.border_color)
        self.root.geometry(f"+{self.pos_x}+{self.pos_y}")

        self.frame = tk.Frame(self.root, bg=self.bg_color, highlightbackground=self.border_color, highlightthickness=1)
        self.frame.pack(fill="both", expand=True)

        self.label = tk.Label(
            self.frame,
            text="Pronto",
            bg=self.bg_color,
            fg=self.fg_color,
            font=(self.font_family, self.font_size, "bold"),
            wraplength=self.max_width,
            justify="left",
            padx=12,
            pady=6,
            cursor="hand2"
        )
        self.label.pack(fill="both", expand=True)

        # basta il bind su root, gli eventi di frame e label arrivano comunque qui
        self.root.bind("<ButtonPress-1>", self._on_press)
        self.root.bind("<B1-Motion>", self._on_motion)
        self.root.bind("<ButtonRelease-1>", self._on_release)
        self.root.bind("<Button-2>", lambda e: self.nascondi())
        self.root.bind("<Button-3>", lambda e: self.nascondi())
        self.root.bind("<Escape>", lambda e: self.nascondi())

        self._apply_win32_stealth()
        self.root.withdraw()
        self.visible = False

    def _poll_ui_queue(self):
        while True:
            try:
                fn, args = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args)
            except tk.TclError:
                return
            except Exception as e:
                log.exception(f"Errore aggiornamento riquadro: {e}")
        try:
            self.root.after(50, self._poll_ui_queue)
        except tk.TclError:
            pass

    def _apply_win32_stealth(self):
        try:
            self.root.update_idletasks()
            user32 = ctypes.windll.user32
            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND

            hwnd = user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()

            GWL_EXSTYLE = -20
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000

            # su Python 64-bit servono le versioni Ptr per non troncare gli handle
            get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            get_long.argtypes = [wintypes.HWND, ctypes.c_int]
            get_long.restype = ctypes.c_ssize_t
            set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            set_long.restype = ctypes.c_ssize_t

            style = get_long(hwnd, GWL_EXSTYLE)
            set_long(hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        except Exception as e:
            log.debug(f"Errore Win32 stealth: {e}")

    def _on_press(self, event):
        self._drag_start_x = event.x_root
        self._drag_start_y = event.y_root
        self._has_dragged = False

    def _on_motion(self, event):
        dx = abs(event.x_root - self._drag_start_x)
        dy = abs(event.y_root - self._drag_start_y)
        if dx > 4 or dy > 4:
            self._has_dragged = True
            new_x = self.root.winfo_x() + (event.x_root - self._drag_start_x)
            new_y = self.root.winfo_y() + (event.y_root - self._drag_start_y)
            self._drag_start_x = event.x_root
            self._drag_start_y = event.y_root
            self.root.geometry(f"+{new_x}+{new_y}")

    def _on_release(self, event):
        if not self._has_dragged:
            # Singolo click sul riquadro -> chiudi immediatamente!
            self.nascondi()

    def mostra(self):
        if self._hide_timer:
            self.root.after_cancel(self._hide_timer)
            self._hide_timer = None
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", self.opacity)
        self._apply_win32_stealth()
        self.visible = True

    def nascondi(self):
        if self._hide_timer:
            self.root.after_cancel(self._hide_timer)
            self._hide_timer = None
        self.root.withdraw()
        self.visible = False

    def salva_ultimo_contenuto(self, risposta):
        self._last_content = risposta

    def toggle(self):
        if self.visible:
            self.nascondi()
        else:
            self.mostra_risposta(self._last_content)

    def mostra_risposta(self, risposta):
        self._last_content = risposta
        self.label.config(text=risposta)
        self.mostra()

        # Timer auto-nascondi (predefinito 5 secondi)
        if self.auto_hide_sec > 0:
            self._hide_timer = self.root.after(int(self.auto_hide_sec * 1000), self.nascondi)

    def post(self, fn, *args):
        self._ui_queue.put((fn, args))

_overlay_instance = None

# =========================================================
# GESTIONE SCREENSHOT
# =========================================================
def salva_screenshot(screenshot):
    if not CONFIG["salva_screenshot"]:
        return
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    path = os.path.join(SCREENSHOT_DIR, f"shot_{ts}.png")
    try:
        screenshot.save(path, format="PNG")
        log.debug(f"Screenshot salvato: {path}")
    except Exception as e:
        log.warning(f"Impossibile salvare screenshot: {e}")

# =========================================================
# ROUTING INTELLIGENTE RISULTATO AI
# =========================================================
def copia_negli_appunti(testo):
    # su Windows gli appunti possono essere occupati per un attimo da un'altra app
    for tentativo in range(3):
        try:
            pyperclip.copy(testo)
            return True
        except Exception as e:
            if tentativo < 2:
                time.sleep(0.1)
            else:
                log.warning(f"Impossibile copiare negli appunti: {e}")
    return False

def leggi_appunti():
    for tentativo in range(3):
        try:
            return pyperclip.paste()
        except Exception as e:
            if tentativo < 2:
                time.sleep(0.1)
            else:
                log.warning(f"Impossibile leggere gli appunti: {e}")
    return ""

def elabora_risultato_ai(risultato, copia_appunti=True):
    if not risultato:
        log.warning("Nessuna risposta ottenuta da Gemini.")
        return

    tipo = classifica_tipo_risposta(risultato)
    log.info(f"Tipo risposta classificato: {tipo} | Lunghezza: {len(risultato)} car")

    if copia_appunti or _overlay_instance is None:
        if copia_negli_appunti(risultato):
            log.info(f"Risposta copiata negli appunti: {risultato[:80]!r}{'...' if len(risultato) > 80 else ''}")

    auto_mostra = CONFIG.get("auto_mostra_su_risposta", False)

    if _overlay_instance:
        if not copia_appunti or auto_mostra:
            log.info("Apertura automatica banner richiesta -> Mostro banner fluttuante")
            _overlay_instance.post(_overlay_instance.mostra_risposta, risultato)
        else:
            _overlay_instance.post(_overlay_instance.salva_ultimo_contenuto, risultato)
            log.info("Risposta pronta negli appunti. Banner tenuto nascosto (premi Alt+S per vederlo).")
            _overlay_instance.post(_overlay_instance.nascondi)

# =========================================================
# WORKER DELLE AZIONI
# =========================================================
def _worker_screenshot(copia_appunti):
    desc = "Standard (Smart)" if copia_appunti else "Solo Riquadro Forzato"
    log.info(f"=== Hotkey Screenshot ({desc}) ===")
    try:
        t0 = time.time()
        screenshot = pyautogui.screenshot()
        log.debug(f"Screenshot in {time.time()-t0:.2f}s ({screenshot.size[0]}x{screenshot.size[1]})")
        salva_screenshot(screenshot)

        # JPEG riduce molto i byte inviati a Gemini rispetto a un PNG full-HD
        buf = io.BytesIO()
        screenshot.convert("RGB").save(buf, format="JPEG", quality=88)
        img_bytes = buf.getvalue()

        risultato = chiedi_al_modello_migliore(img_bytes)

        if risultato:
            elabora_risultato_ai(risultato, copia_appunti=copia_appunti)
        else:
            log.warning("Nessuna risposta ottenuta da Gemini.")
    except Exception as e:
        log.exception(f"Errore durante elaborazione screenshot: {e}")
    finally:
        time.sleep(0.2)
        if _processing_lock.locked():
            _processing_lock.release()
        log.info("=== Elaborazione screenshot completata ===")

def _worker_testo(copia_appunti):
    desc = "Standard (Smart)" if copia_appunti else "Solo Riquadro Forzato"
    log.info(f"=== Hotkey Testo Appunti ({desc}) ===")
    try:
        testo = leggi_appunti()
        if not testo or not testo.strip():
            log.warning("Nessun testo trovato negli appunti.")
            return

        testo = testo.strip()
        log.info(f"Testo letto dagli appunti ({len(testo)} char): {testo[:80]!r}...")

        risultato = chiedi_al_modello_migliore(testo)

        if risultato:
            elabora_risultato_ai(risultato, copia_appunti=copia_appunti)
        else:
            log.warning("Nessuna risposta ottenuta da Gemini.")
    except Exception as e:
        log.exception(f"Errore durante elaborazione testo: {e}")
    finally:
        time.sleep(0.2)
        if _processing_lock.locked():
            _processing_lock.release()
        log.info("=== Elaborazione testo completata ===")

def attiva_screenshot(copia_appunti=True):
    if not _processing_lock.acquire(blocking=False):
        log.debug("Richiesta screenshot ignorata: elaborazione precedente in corso.")
        return
    try:
        threading.Thread(target=_worker_screenshot, args=(copia_appunti,), daemon=True).start()
    except Exception:
        _processing_lock.release()
        raise

def attiva_testo(copia_appunti=True):
    if not _processing_lock.acquire(blocking=False):
        log.debug("Richiesta testo ignorata: elaborazione precedente in corso.")
        return
    try:
        threading.Thread(target=_worker_testo, args=(copia_appunti,), daemon=True).start()
    except Exception:
        _processing_lock.release()
        raise

def is_riquadro_enabled():
    # Flag da riga di comando hanno priorità massima
    if "--no-riquadro" in sys.argv or "--no-overlay" in sys.argv or "--senza-riquadro" in sys.argv:
        return False
    if "--riquadro" in sys.argv or "--overlay" in sys.argv or "--con-riquadro" in sys.argv:
        return True
    # Impostazione in config.json
    if "abilita_riquadro" in CONFIG:
        return bool(CONFIG["abilita_riquadro"])
    if "riquadro" in CONFIG and isinstance(CONFIG["riquadro"], dict) and "abilitato" in CONFIG["riquadro"]:
        return bool(CONFIG["riquadro"]["abilitato"])
    return False

# =========================================================
# MAIN
# =========================================================
def main():
    global _overlay_instance

    if not acquire_single_instance_lock():
        log.warning("Lock non acquisito: un'altra istanza è già in esecuzione. Uscita.")
        sys.exit(0)

    principale = CONFIG["modello_principale"]
    fallbacks = CONFIG["modelli_fallback"]

    hk_screen = CONFIG.get("hotkey_screenshot", CONFIG.get("hotkey", "alt+q"))
    hk_testo = CONFIG.get("hotkey_testo", "alt+w")
    hk_screen_box = CONFIG.get("hotkey_screenshot_solo_riquadro", "alt+a")
    hk_testo_box = CONFIG.get("hotkey_testo_solo_riquadro", "alt+e")
    hk_toggle = CONFIG.get("hotkey_mostra_riquadro", "alt+s")
    hk_exit = CONFIG.get("tasto_uscita", "f12")

    riquadro_attivo = is_riquadro_enabled()

    log.info("=" * 65)
    log.info(f"GeminiSnip avviato — Modalità: {'Con Riquadro Invisibile' if riquadro_attivo else 'Senza Riquadro (100% Solo Appunti)'}")
    log.info(f"PID: {os.getpid()}")
    log.info(f"Chiavi Gemini: {len(rotator.keys)}")
    log.info(f"Modello Principale: {principale}")
    log.info(f"Modelli Fallback: {', '.join(fallbacks)}")
    log.info(f"Riquadro Fluttuante: {'ATTIVO' if riquadro_attivo else 'DISATTIVATO'}")
    log.info("-" * 65)
    log.info(f"Screenshot -> Appunti:         {hk_screen.upper()}")
    log.info(f"Testo copiato -> Appunti:      {hk_testo.upper()}")
    if riquadro_attivo:
        log.info(f"Screenshot -> Solo Riquadro:   {hk_screen_box.upper()}")
        log.info(f"Testo copiato -> Solo Riquadro:{hk_testo_box.upper()}")
        log.info(f"Mostra/Nascondi Riquadro:      {hk_toggle.upper()}")
    log.info(f"Tasto Chiusura:                {hk_exit.upper()}")
    log.info("=" * 65)

    if riquadro_attivo:
        root = tk.Tk()
        _overlay_instance = OverlayWindow(root, CONFIG)

        def on_exit():
            log.info("Chiusura programma richiesta dall'utente.")
            try:
                keyboard.unhook_all()
            except Exception:
                pass
            try:
                root.destroy()
            except Exception:
                pass

        try:
            keyboard.add_hotkey(hk_screen, lambda: attiva_screenshot(copia_appunti=True))
            keyboard.add_hotkey(hk_testo, lambda: attiva_testo(copia_appunti=True))
            keyboard.add_hotkey(hk_screen_box, lambda: attiva_screenshot(copia_appunti=False))
            keyboard.add_hotkey(hk_testo_box, lambda: attiva_testo(copia_appunti=False))
            keyboard.add_hotkey(hk_toggle, lambda: _overlay_instance.post(_overlay_instance.toggle))
            keyboard.add_hotkey(hk_exit, lambda: _overlay_instance.post(on_exit))
            log.info("Tutte le hotkey registrate con successo (modalità con riquadro).")
            root.mainloop()
        except BaseException as e:
            log.exception(f"Eccezione nel ciclo principale: {e}")
        finally:
            release_single_instance_lock()
            log.info("Programma terminato.")
            logging.shutdown()
    else:
        # Modalità 100% invisibile / headless: nessun riquadro, nessuna finestra
        _overlay_instance = None
        try:
            keyboard.add_hotkey(hk_screen, lambda: attiva_screenshot(copia_appunti=True))
            keyboard.add_hotkey(hk_testo, lambda: attiva_testo(copia_appunti=True))
            # Se l'utente preme i tasti alternativi, copiano comunque negli appunti per sicurezza
            keyboard.add_hotkey(hk_screen_box, lambda: attiva_screenshot(copia_appunti=True))
            keyboard.add_hotkey(hk_testo_box, lambda: attiva_testo(copia_appunti=True))
            keyboard.add_hotkey(hk_toggle, lambda: log.debug("Hotkey riquadro premuta, ma il riquadro è disabilitato."))
            log.info("Hotkey registrate con successo (modalità SENZA riquadro). In attesa di comandi...")
            keyboard.wait(hk_exit)
            log.info("Chiusura programma richiesta dall'utente (tasto uscita premuto).")
        except BaseException as e:
            log.exception(f"Eccezione nel ciclo principale (senza riquadro): {e}")
        finally:
            try:
                keyboard.unhook_all()
            except Exception:
                pass
            release_single_instance_lock()
            log.info("Programma terminato.")
            logging.shutdown()

if __name__ == "__main__":
    main()
