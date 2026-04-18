"""
monitor.py — Ollama Desktop Widget
Polls a remote Ollama server and displays GPU stats, loaded models, and server health.
Stdlib only (tkinter, urllib, subprocess, threading, json, datetime).
"""

import json
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from urllib.request import urlopen

# ─── CONFIG ───────────────────────────────────────────────────────────────────
HOST          = '192.168.0.5'
PORT          = 11434
SSH_USER      = 'jbmodel'
POLL_INTERVAL = 5       # seconds between polls
HTTP_TIMEOUT  = 4       # seconds for HTTP requests
SSH_TIMEOUT   = 5       # seconds for SSH subprocess
# ──────────────────────────────────────────────────────────────────────────────

# ─── COLORS ───────────────────────────────────────────────────────────────────
BG           = '#0a0a0e'
PANEL        = '#111118'
PANEL2       = '#18181f'
ACCENT       = '#c9a84c'
ACCENT_DIM   = '#8a6e2a'
RED          = '#cc2222'
YELLOW       = '#c9a84c'
WHITE        = '#d4cfc4'
DIMGRAY      = '#7a7568'
BAR_BG       = '#2a2820'
BORDER       = '#3d3320'
ONLINE_COLOR = '#3aab6e'
# ──────────────────────────────────────────────────────────────────────────────


def fetch_ollama(path):
    """GET http://HOST:PORT/<path>, return parsed JSON or None."""
    url = f'http://{HOST}:{PORT}{path}'
    try:
        with urlopen(url, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except Exception:
        return None


def fetch_gpu_stats():
    """
    SSH into the model server, run nvidia-smi, parse CSV.
    Returns a list of GPU dicts with keys:
    index, name, temp, util, mem_used, mem_total.
    Falls back to a single N/A entry on failure.
    """
    na = [{
        'index': '—',
        'name': 'N/A',
        'temp': 'N/A',
        'util': 'N/A',
        'mem_used': 'N/A',
        'mem_total': 'N/A',
    }]
    cmd = [
        'ssh',
        '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=4',
        '-o', 'StrictHostKeyChecking=no',
        '-o', 'LogLevel=ERROR',
        f'{SSH_USER}@{HOST}',
        'nvidia-smi',
        '--query-gpu=index,name,temperature.gpu,utilization.gpu,memory.used,memory.total',
        '--format=csv,noheader,nounits',
    ]
    # CREATE_NO_WINDOW suppresses the cmd flash on Windows; harmless on other OS
    _no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=SSH_TIMEOUT,
            creationflags=_no_window,
        )
        if result.returncode != 0:
            return na
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            return na

        gpus = []
        for line in lines:
            parts = [p.strip() for p in line.split(',')]
            if len(parts) < 6:
                continue
            gpus.append({
                'index':     parts[0],
                'name':      parts[1],
                'temp':      parts[2],
                'util':      parts[3],
                'mem_used':  parts[4],
                'mem_total': parts[5],
            })
        return gpus or na
    except Exception:
        return na


def truncate_text(text, max_len):
    if len(text) <= max_len:
        return text
    if max_len <= 1:
        return text[:max_len]
    return text[:max_len - 1] + '…'


def format_gib(size_bytes):
    try:
        gib = int(size_bytes) / (1024 ** 3)
        return f'{gib:.1f} GiB'
    except (TypeError, ValueError):
        return 'N/A'


def format_expiry(expires_at):
    if not expires_at:
        return 'No expiry'
    try:
        dt = datetime.strptime(expires_at, '%Y-%m-%dT%H:%M:%SZ')
        return dt.strftime('%H:%M:%S UTC')
    except ValueError:
        return expires_at


def ratio_to_color(ratio):
    if ratio < 0.60:
        return ONLINE_COLOR
    if ratio < 0.90:
        return YELLOW
    return RED


class OllamaMonitor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Society — Ollama Monitor')
        self.configure(bg=BG)
        self.geometry('420x760')
        self.minsize(360, 420)
        self.resizable(True, True)
        self.attributes('-topmost', True)

        # Shared state — written by poller thread, read by UI thread
        self._lock = threading.Lock()
        self._state = {
            'online':       False,
            'version':      '',
            'gpus':         [{
                'index': '—',
                'name': '—',
                'temp': '—',
                'util': '—',
                'mem_used': '—',
                'mem_total': '—',
            }],
            'active':       [],
            'installed':    [],
            'last_updated': '—',
        }

        self._dirty = threading.Event()   # poller sets this when new data is ready
        self._resize_after_id = None
        self._scroll_windows = {}
        self._gpu_cards = {}
        self._gpu_order = []
        self._active_cards = {}
        self._active_order = []
        self._build_ui()
        self._start_poller()
        self.bind('<Configure>', self._schedule_resize_refresh)
        self.after(200, self._check_dirty)

    # ── UI Construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        PAD = 10

        # ── Header ────────────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg=BG, pady=6)
        hdr.pack(fill='x', padx=PAD)

        self._dot = tk.Label(hdr, text='●', font=('Consolas', 14), bg=BG, fg=RED)
        self._dot.pack(side='left')

        self._hdr_label = tk.Label(
            hdr, text=f'  {HOST}:{PORT}  OFFLINE',
            font=('Consolas', 11, 'bold'), bg=BG, fg=WHITE
        )
        self._hdr_label.pack(side='left')

        self._ver_label = tk.Label(
            hdr, text='', font=('Consolas', 9), bg=BG, fg=DIMGRAY
        )
        self._ver_label.pack(side='right')

        body = tk.PanedWindow(
            self,
            orient='vertical',
            bg=BG,
            bd=0,
            sashwidth=10,
            opaqueresize=True,
        )
        body.pack(fill='both', expand=True, padx=PAD, pady=(0, 4))
        self._body = body

        # ── GPU Panel ─────────────────────────────────────────────────────────
        gpu_outer, gpu_panel = self._section(body, 'GPUs')
        self._gpu_panel = gpu_panel
        self._gpu_empty = tk.Label(
            gpu_panel, text='No GPU data', font=('Consolas', 9),
            bg=PANEL, fg=DIMGRAY, anchor='w', justify='left'
        )
        self._gpu_empty.pack(fill='x', pady=(0, 2))
        self._gpu_container = self._scrollable_panel(gpu_panel, PANEL)
        body.add(gpu_outer, minsize=110)

        # ── Active Models Panel ───────────────────────────────────────────────
        active_outer, active_panel = self._section(body, 'Active Models')
        self._active_empty = tk.Label(
            active_panel, text='None loaded', font=('Consolas', 9),
            bg=PANEL, fg=DIMGRAY, anchor='w', justify='left'
        )
        self._active_empty.pack(fill='x', pady=(0, 2))
        self._active_container = self._scrollable_panel(active_panel, PANEL)
        body.add(active_outer, minsize=110)

        # ── Installed Models Panel ────────────────────────────────────────────
        inst_outer, inst_panel = self._section(body, 'Installed Models')
        self._inst_count = tk.Label(
            inst_panel, text='0 models', font=('Consolas', 9),
            bg=PANEL, fg=DIMGRAY, anchor='w'
        )
        self._inst_count.pack(fill='x')

        scroll_frame = tk.Frame(inst_panel, bg=PANEL)
        scroll_frame.pack(fill='both', expand=True, pady=(2, 4))

        scrollbar = tk.Scrollbar(scroll_frame, orient='vertical', width=10)
        self._inst_listbox = tk.Listbox(
            scroll_frame, font=('Consolas', 9), bg=PANEL2, fg=WHITE,
            selectbackground=ACCENT, selectforeground=BG,
            yscrollcommand=scrollbar.set, height=6,
            borderwidth=0, highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=BORDER,
            activestyle='none',
        )
        scrollbar.config(command=self._inst_listbox.yview)
        self._inst_listbox.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        body.add(inst_outer, minsize=120)

        # ── Footer ────────────────────────────────────────────────────────────
        ftr = tk.Frame(self, bg=BG, pady=4)
        ftr.pack(fill='x', padx=PAD)
        self._footer = tk.Label(
            ftr, text='Last updated: —', font=('Consolas', 8),
            bg=BG, fg=DIMGRAY
        )
        self._footer.pack(side='left')

    def _section(self, parent, title):
        """Create a titled panel section, return outer + inner frames."""
        outer = tk.Frame(parent, bg=BG, pady=4)
        tk.Label(outer, text=title.upper(), font=('Consolas', 8, 'bold'),
                 bg=BG, fg=ACCENT).pack(anchor='w')
        inner = tk.Frame(
            outer, bg=PANEL, padx=6, pady=4,
            highlightbackground=BORDER, highlightthickness=1, bd=0,
        )
        inner.pack(fill='both', expand=True)
        return outer, inner

    def _scrollable_panel(self, parent, bg):
        wrapper = tk.Frame(parent, bg=bg)
        wrapper.pack(fill='both', expand=True)

        canvas = tk.Canvas(
            wrapper,
            bg=bg,
            bd=0,
            highlightthickness=0,
            relief='flat',
        )
        scrollbar = tk.Scrollbar(wrapper, orient='vertical', command=canvas.yview, width=10)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        content = tk.Frame(canvas, bg=bg)
        window_id = canvas.create_window((0, 0), window=content, anchor='nw')

        content.bind(
            '<Configure>',
            lambda _event, c=canvas: c.configure(scrollregion=c.bbox('all'))
        )
        canvas.bind(
            '<Configure>',
            lambda event, c=canvas, win=window_id: c.itemconfigure(win, width=event.width)
        )

        self._scroll_windows[content] = (canvas, window_id)
        return content

    def _kv_row(self, parent, key, value, bg=PANEL):
        """Single key: value row inside a panel. Returns value Label."""
        row = tk.Frame(parent, bg=bg)
        row.pack(fill='x', pady=1)
        tk.Label(row, text=key, width=8, anchor='w',
                 font=('Consolas', 9), bg=bg, fg=DIMGRAY).pack(side='left')
        val = tk.Label(row, text=value, font=('Consolas', 9), bg=bg, fg=WHITE,
                       anchor='w')
        val.pack(side='left', fill='x', expand=True)
        return val

    def _set_bar(self, outer, inner, ratio, color):
        ratio = max(0.0, min(1.0, ratio))
        outer_w = outer.winfo_width()
        if outer_w <= 1:
            outer.update_idletasks()
            outer_w = outer.winfo_width()
        bar_w = int(outer_w * ratio)
        inner.config(bg=color)
        inner.place_configure(width=bar_w)

    def _gpu_title(self, gpu):
        index = str(gpu.get('index', '—')).strip()
        if index in ('', 'N/A', '—'):
            return 'GPU'
        return f'GPU {index}'

    def _safe_int(self, value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _sum_gpu_memory(self, gpus):
        total = 0
        any_values = False
        for gpu in gpus:
            mem_total = self._safe_int(gpu.get('mem_total'))
            if mem_total is None:
                continue
            total += mem_total
            any_values = True
        return total if any_values else None

    def _schedule_resize_refresh(self, event):
        if event.widget is not self:
            return
        if self._resize_after_id is not None:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(120, self._refresh_on_resize)

    def _refresh_on_resize(self):
        self._resize_after_id = None
        self._refresh_ui()

    def _get_gpu_card(self, gpu_key):
        card_data = self._gpu_cards.get(gpu_key)
        if card_data:
            return card_data

        card = tk.Frame(
            self._gpu_container, bg=PANEL2, padx=6, pady=5,
            highlightbackground=BORDER, highlightthickness=1, bd=0,
        )

        header = tk.Frame(card, bg=PANEL2)
        header.pack(fill='x')

        title_label = tk.Label(
            header, text='GPU', font=('Consolas', 9, 'bold'),
            bg=PANEL2, fg=ACCENT, anchor='w'
        )
        title_label.pack(side='left')

        name_label = tk.Label(
            header, text='—', font=('Consolas', 9),
            bg=PANEL2, fg=WHITE, anchor='e'
        )
        name_label.pack(side='right', fill='x', expand=True)

        temp_label = self._kv_row(card, 'Temp', '—', bg=PANEL2)

        util_label_row = tk.Frame(card, bg=PANEL2)
        util_label_row.pack(fill='x', pady=(2, 0))
        tk.Label(util_label_row, text='Util', width=8, anchor='w',
                 font=('Consolas', 9), bg=PANEL2, fg=DIMGRAY).pack(side='left')
        util_text = tk.Label(
            util_label_row, text='—', font=('Consolas', 9), bg=PANEL2, fg=WHITE
        )
        util_text.pack(side='right')

        util_bar_outer = tk.Frame(card, bg=BAR_BG, height=8,
                                  highlightbackground=BORDER,
                                  highlightthickness=1, bd=0)
        util_bar_outer.pack(fill='x', pady=(3, 4))
        util_bar_outer.pack_propagate(False)
        util_bar = tk.Frame(util_bar_outer, bg=ONLINE_COLOR, height=8, width=0)
        util_bar.place(x=0, y=0, relheight=1.0, width=0)

        vram_frame = tk.Frame(card, bg=PANEL2)
        vram_frame.pack(fill='x', pady=(2, 0))
        tk.Label(vram_frame, text='VRAM', width=8, anchor='w',
                 font=('Consolas', 9), bg=PANEL2, fg=DIMGRAY).pack(side='left')
        vram_text = tk.Label(
            vram_frame, text='—', font=('Consolas', 9), bg=PANEL2, fg=WHITE
        )
        vram_text.pack(side='right')

        vram_bar_outer = tk.Frame(card, bg=BAR_BG, height=8,
                                  highlightbackground=BORDER,
                                  highlightthickness=1, bd=0)
        vram_bar_outer.pack(fill='x', pady=(3, 0))
        vram_bar_outer.pack_propagate(False)
        vram_bar = tk.Frame(vram_bar_outer, bg=ONLINE_COLOR, height=8, width=0)
        vram_bar.place(x=0, y=0, relheight=1.0, width=0)

        card_data = {
            'card': card,
            'title_label': title_label,
            'name_label': name_label,
            'temp_label': temp_label,
            'util_text': util_text,
            'util_bar_outer': util_bar_outer,
            'util_bar': util_bar,
            'vram_text': vram_text,
            'vram_bar_outer': vram_bar_outer,
            'vram_bar': vram_bar,
        }
        self._gpu_cards[gpu_key] = card_data
        return card_data

    def _render_gpu_cards(self, gpus):
        if not gpus:
            self._gpu_empty.pack(fill='x', pady=(0, 2))
            for key in list(self._gpu_order):
                self._gpu_cards[key]['card'].pack_forget()
            self._gpu_order = []
            return

        self._gpu_empty.pack_forget()

        current_order = []
        for gpu in gpus:
            gpu_key = str(gpu.get('index', len(current_order)))
            current_order.append(gpu_key)
            card_data = self._get_gpu_card(gpu_key)

            card_data['title_label'].config(text=self._gpu_title(gpu))
            card_data['name_label'].config(text=truncate_text(gpu.get('name', '—'), 28))

            temp = gpu.get('temp', 'N/A')
            temp_color = WHITE
            if temp not in ('N/A', '—', ''):
                temp_value = self._safe_int(temp)
                if temp_value is not None:
                    temp_color = ONLINE_COLOR if temp_value < 70 else (YELLOW if temp_value < 85 else RED)
            card_data['temp_label'].config(
                text=f"{temp}°C" if temp not in ('N/A', '—') else temp,
                fg=temp_color,
            )

            util_value = self._safe_int(gpu.get('util'))
            if util_value is None:
                card_data['util_text'].config(text='N/A', fg=WHITE)
                self._set_bar(card_data['util_bar_outer'], card_data['util_bar'], 0.0, ONLINE_COLOR)
            else:
                util_ratio = util_value / 100.0
                util_color = ratio_to_color(util_ratio)
                card_data['util_text'].config(text=f'{util_value}% ', fg=util_color)
                self._set_bar(card_data['util_bar_outer'], card_data['util_bar'], util_ratio, util_color)

            used_mib = self._safe_int(gpu.get('mem_used'))
            total_mib = self._safe_int(gpu.get('mem_total'))
            if used_mib is None or total_mib in (None, 0):
                card_data['vram_text'].config(text='N/A', fg=WHITE)
                self._set_bar(card_data['vram_bar_outer'], card_data['vram_bar'], 0.0, ONLINE_COLOR)
            else:
                ratio = used_mib / total_mib
                vram_color = ratio_to_color(ratio)
                card_data['vram_text'].config(
                    text=f'{used_mib} / {total_mib} MiB ({ratio * 100:.0f}%)',
                    fg=vram_color,
                )
                self._set_bar(card_data['vram_bar_outer'], card_data['vram_bar'], ratio, vram_color)

        if current_order != self._gpu_order:
            for key in list(self._gpu_cards):
                self._gpu_cards[key]['card'].pack_forget()
            for key in current_order:
                self._gpu_cards[key]['card'].pack(fill='x', pady=(0, 4))
            self._gpu_order = current_order
        else:
            for key in current_order:
                if not self._gpu_cards[key]['card'].winfo_manager():
                    self._gpu_cards[key]['card'].pack(fill='x', pady=(0, 4))

        for key in list(self._gpu_cards):
            if key not in current_order:
                self._gpu_cards[key]['card'].pack_forget()

    def _get_active_card(self, model_name):
        card_data = self._active_cards.get(model_name)
        if card_data:
            return card_data

        card = tk.Frame(
            self._active_container, bg=PANEL2, padx=6, pady=5,
            highlightbackground=BORDER, highlightthickness=1, bd=0,
        )

        header = tk.Frame(card, bg=PANEL2)
        header.pack(fill='x')

        name_label = tk.Label(
            header, text='—', font=('Consolas', 9, 'bold'),
            bg=PANEL2, fg=WHITE, anchor='w'
        )
        name_label.pack(side='left', fill='x', expand=True)

        size_label = tk.Label(
            header, text='—', font=('Consolas', 8),
            bg=PANEL2, fg=ACCENT, anchor='e'
        )
        size_label.pack(side='right')

        bar_outer = tk.Frame(card, bg=BAR_BG, height=8,
                             highlightbackground=BORDER,
                             highlightthickness=1, bd=0)
        bar_outer.pack(fill='x', pady=(4, 4))
        bar_outer.pack_propagate(False)

        bar_inner = tk.Frame(bar_outer, bg=ACCENT, height=8, width=0)
        bar_inner.place(x=0, y=0, relheight=1.0, width=0)

        footer = tk.Frame(card, bg=PANEL2)
        footer.pack(fill='x')
        expiry_label = tk.Label(
            footer, text='Expiry: —', font=('Consolas', 8),
            bg=PANEL2, fg=DIMGRAY, anchor='w'
        )
        expiry_label.pack(side='left')

        card_data = {
            'card': card,
            'name_label': name_label,
            'size_label': size_label,
            'bar_outer': bar_outer,
            'bar_inner': bar_inner,
            'expiry_label': expiry_label,
        }
        self._active_cards[model_name] = card_data
        return card_data

    def _render_active_models(self, active, gpus):
        total_mib = self._sum_gpu_memory(gpus)

        if not active:
            self._active_empty.pack(fill='x', pady=(0, 2))
            for name in list(self._active_order):
                self._active_cards[name]['card'].pack_forget()
            self._active_order = []
            return

        self._active_empty.pack_forget()

        current_order = []
        for model in active:
            model_name = model.get('name', '?')
            current_order.append(model_name)
            card_data = self._get_active_card(model_name)

            card_data['name_label'].config(text=truncate_text(model_name, 28))

            size_bytes = model.get('size_vram', 0)
            card_data['size_label'].config(text=format_gib(size_bytes))

            try:
                size_mib = int(size_bytes) / (1024 ** 2)
            except (TypeError, ValueError):
                size_mib = 0

            ratio = 0.0
            if total_mib and total_mib > 0:
                ratio = size_mib / total_mib

            self._set_bar(
                card_data['bar_outer'],
                card_data['bar_inner'],
                ratio,
                ratio_to_color(ratio),
            )
            card_data['expiry_label'].config(
                text=f'Expiry: {format_expiry(model.get("expires_at"))}'
            )

        if current_order != self._active_order:
            for name in list(self._active_cards):
                self._active_cards[name]['card'].pack_forget()
            for name in current_order:
                self._active_cards[name]['card'].pack(fill='x', pady=(0, 4))
            self._active_order = current_order
        else:
            for name in current_order:
                if not self._active_cards[name]['card'].winfo_manager():
                    self._active_cards[name]['card'].pack(fill='x', pady=(0, 4))

        for name in list(self._active_cards):
            if name not in current_order:
                self._active_cards[name]['card'].pack_forget()

    # ── Polling Thread ─────────────────────────────────────────────────────────

    def _start_poller(self):
        t = threading.Thread(target=self._poll_loop, daemon=True)
        t.start()

    def _check_dirty(self):
        """Called on the tkinter main thread every 500ms. Redraws only when poller has new data."""
        if self._dirty.is_set():
            self._dirty.clear()
            self._refresh_ui()
        self.after(500, self._check_dirty)

    def _poll_loop(self):
        while True:
            version_data = fetch_ollama('/api/version')
            online = version_data is not None
            version_str = version_data.get('version', '') if online else ''

            ps_data = fetch_ollama('/api/ps') if online else None
            tags_data = fetch_ollama('/api/tags') if online else None

            # Active models: models currently loaded in VRAM
            active = []
            if ps_data and 'models' in ps_data:
                active = [
                    {
                        'name': m.get('name', '?'),
                        'size_vram': m.get('size_vram', 0),
                        'expires_at': m.get('expires_at'),
                    }
                    for m in ps_data['models']
                ]

            # Installed models: all models known to the server
            installed = []
            if tags_data and 'models' in tags_data:
                installed = [m.get('name', '?') for m in tags_data['models']]

            gpu = fetch_gpu_stats()
            ts = datetime.now().strftime('%H:%M:%S')

            with self._lock:
                self._state.update({
                    'online':       online,
                    'version':      version_str,
                    'gpus':         gpu,
                    'active':       active,
                    'installed':    installed,
                    'last_updated': ts,
                })
            self._dirty.set()   # signal UI thread to redraw

            # Sleep in small increments so the thread exits quickly on destroy
            import time
            for _ in range(POLL_INTERVAL * 10):
                time.sleep(0.1)

    # ── UI Refresh ────────────────────────────────────────────────────────────

    def _refresh_ui(self):
        with self._lock:
            s = dict(self._state)
            gpus = [dict(gpu) for gpu in self._state['gpus']]
            active = list(self._state['active'])
            installed = list(self._state['installed'])

        # Header
        if s['online']:
            self._dot.config(fg=ONLINE_COLOR)
            ver = f" v{s['version']}" if s['version'] else ''
            self._hdr_label.config(
                text=f"  {HOST}:{PORT}  ONLINE", fg=WHITE
            )
            self._ver_label.config(text=ver)
        else:
            self._dot.config(fg=RED)
            self._hdr_label.config(
                text=f"  {HOST}:{PORT}  OFFLINE", fg=RED
            )
            self._ver_label.config(text='')

        # GPUs
        self._render_gpu_cards(gpus)

        # Active Models
        self._render_active_models(active, gpus)

        # Installed Models
        self._inst_count.config(
            text=f"{len(installed)} model{'s' if len(installed) != 1 else ''}"
        )
        self._inst_listbox.delete(0, 'end')
        for name in installed:
            self._inst_listbox.insert('end', name)

        # Footer
        self._footer.config(text=f"Last updated: {s['last_updated']}")


if __name__ == '__main__':
    app = OllamaMonitor()
    app.mainloop()
