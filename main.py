"""
PC MONITOR v2.0  |  CYBER TECH
Monitor de desempenho para Windows em um único arquivo.
Usa apenas a biblioteca padrão do Python (nenhuma instalação extra).

Funções:
  - CPU, RAM, disco do sistema e rede em tempo real (com gráficos)
  - Gerenciador de processos: filtro, ordenação, agrupar por nome, encerrar processo
  - Todos os discos/unidades com barra de uso
  - Velocidade de download/upload, totais da sessão e latência (ping)
  - Bateria e tempo ligado (uptime)
  - Alertas configuráveis (CPU/RAM/Disco) com histórico e aviso sonoro
  - Exportar histórico (CSV), lista de processos (CSV) e relatório do sistema (TXT)
  - Configurações salvas automaticamente
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import ctypes
from ctypes import wintypes
import csv
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

if platform.system() != "Windows":
    print("Este programa funciona apenas no Windows.")
    sys.exit(1)

import winreg
import winsound


# ==============================
# CONFIGURAÇÕES
# ==============================

APP_NAME = "PC MONITOR"
APP_VERSION = "2.0"

BG = "#0B0F19"
PANEL = "#131B2B"
PANEL2 = "#192438"
BORDER = "#26334A"
ACCENT = "#9B5CFF"
BLUE = "#35B8FF"
GREEN = "#31D69B"
ORANGE = "#FFB547"
RED = "#FF5577"
WHITE = "#F0F2FA"
MUTED = "#8793AA"

HISTORY = 90                      # pontos nos gráficos
SYSTEM_DRIVE = os.environ.get("SystemDrive", "C:") + "\\"
SETTINGS_FILE = Path.home() / ".pc_monitor_settings.json"
PING_HOST = "8.8.8.8"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
WRAP32 = 2 ** 32

PROTECTED_PROCESSES = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe",
    "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "dwm.exe",
    "memory compression",
}

DEFAULT_SETTINGS = {
    "interval": 1000,
    "cpu_alert": 90,
    "ram_alert": 90,
    "disk_alert": 90,
    "always_on_top": False,
    "sound": True,
}


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            settings.update(json.load(file))
    except (OSError, ValueError):
        pass
    return settings


def save_settings(settings):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=2)
    except OSError:
        pass


# ==============================
# MONITORAMENTO DO WINDOWS
# ==============================

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
iphlpapi = ctypes.WinDLL("iphlpapi")

kernel32.GetTickCount64.restype = ctypes.c_ulonglong
kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
kernel32.GetDriveTypeW.restype = wintypes.UINT
kernel32.GetOEMCP.restype = wintypes.UINT
kernel32.SetErrorMode(1)  # evita janelas de erro em unidades sem mídia

OEM_ENCODING = f"cp{kernel32.GetOEMCP()}"


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_ulong),
        ("dwHighDateTime", ctypes.c_ulong),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", ctypes.c_wchar * 256),
        ("dwIndex", wintypes.DWORD),
        ("dwType", wintypes.DWORD),
        ("dwMtu", wintypes.DWORD),
        ("dwSpeed", wintypes.DWORD),
        ("dwPhysAddrLen", wintypes.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8),
        ("dwAdminStatus", wintypes.DWORD),
        ("dwOperStatus", wintypes.DWORD),
        ("dwLastChange", wintypes.DWORD),
        ("dwInOctets", wintypes.DWORD),
        ("dwInUcastPkts", wintypes.DWORD),
        ("dwInNUcastPkts", wintypes.DWORD),
        ("dwInDiscards", wintypes.DWORD),
        ("dwInErrors", wintypes.DWORD),
        ("dwInUnknownProtos", wintypes.DWORD),
        ("dwOutOctets", wintypes.DWORD),
        ("dwOutUcastPkts", wintypes.DWORD),
        ("dwOutNUcastPkts", wintypes.DWORD),
        ("dwOutDiscards", wintypes.DWORD),
        ("dwOutErrors", wintypes.DWORD),
        ("dwOutQLen", wintypes.DWORD),
        ("dwDescrLen", wintypes.DWORD),
        ("bDescr", ctypes.c_ubyte * 256),
    ]


def get_cpu_times():
    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()

    if not kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return None

    def convert(ft):
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    return convert(idle), convert(kernel), convert(user)


def get_memory():
    memory = MEMORYSTATUSEX()
    memory.dwLength = ctypes.sizeof(MEMORYSTATUSEX)

    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        return None

    total = memory.ullTotalPhys
    available = memory.ullAvailPhys

    return {
        "total": total,
        "used": total - available,
        "available": available,
        "percent": memory.dwMemoryLoad,
    }


def get_disk(path):
    try:
        disk = shutil.disk_usage(path)
    except OSError:
        return None

    return {
        "path": path,
        "total": disk.total,
        "used": disk.used,
        "free": disk.free,
        "percent": disk.used / disk.total * 100 if disk.total else 0,
    }


def get_drives():
    """Lista todas as unidades (fixas, removíveis e de rede) com uso."""
    names = {2: "Removível", 3: "Local", 4: "Rede"}
    drives = []
    mask = kernel32.GetLogicalDrives()

    for i in range(26):
        if not mask & (1 << i):
            continue

        root = f"{chr(65 + i)}:\\"
        drive_type = kernel32.GetDriveTypeW(root)

        if drive_type not in names:
            continue

        info = get_disk(root)

        if info:
            info["kind"] = names[drive_type]
            drives.append(info)

    return drives


def get_net_counters():
    """Retorna {indice_da_interface: (bytes_recebidos, bytes_enviados)}."""
    size = wintypes.ULONG(0)
    iphlpapi.GetIfTable(None, ctypes.byref(size), False)

    if size.value == 0:
        return None

    buffer = ctypes.create_string_buffer(size.value)

    if iphlpapi.GetIfTable(buffer, ctypes.byref(size), False) != 0:
        return None

    count = ctypes.c_ulong.from_buffer(buffer).value
    row_size = ctypes.sizeof(MIB_IFROW)
    counters = {}

    for i in range(count):
        offset = 4 + i * row_size

        if offset + row_size > len(buffer):
            break

        row = MIB_IFROW.from_buffer_copy(buffer, offset)

        # 24 = loopback | 4 e 5 = conectado / operacional
        if row.dwType == 24 or row.dwOperStatus not in (4, 5):
            continue

        counters[row.dwIndex] = (row.dwInOctets, row.dwOutOctets)

    return counters


def get_battery():
    status = SYSTEM_POWER_STATUS()

    if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None

    if status.BatteryFlag == 128 or status.BatteryLifePercent == 255:
        return None  # sem bateria / desconhecido

    return {
        "percent": status.BatteryLifePercent,
        "plugged": status.ACLineStatus == 1,
        "charging": bool(status.BatteryFlag & 8),
    }


def get_uptime():
    return timedelta(milliseconds=kernel32.GetTickCount64())


def get_cpu_name():
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        )
        value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        winreg.CloseKey(key)
        return " ".join(value.split())
    except OSError:
        return platform.processor() or "Não identificado"


def get_processes():
    try:
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding=OEM_ENCODING,
            errors="replace",
            timeout=8,
            creationflags=NO_WINDOW,
        )

        processes = []

        for row in csv.reader(io.StringIO(result.stdout)):
            if len(row) < 5:
                continue

            digits = re.sub(r"\D", "", row[4])

            processes.append({
                "name": row[0],
                "pid": row[1],
                "memory": int(digits) if digits else 0,  # em KB
                "count": 1,
            })

        return processes

    except Exception:
        return []


def get_ping(host=PING_HOST):
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", "1000", host],
            capture_output=True,
            text=True,
            encoding=OEM_ENCODING,
            errors="replace",
            timeout=4,
            creationflags=NO_WINDOW,
        )

        match = re.search(r"[=<]\s*(\d+)\s*ms", result.stdout, re.IGNORECASE)
        return int(match.group(1)) if match else None

    except Exception:
        return None


# ==============================
# FORMATAÇÃO
# ==============================

def format_bytes(value):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024

    return f"{value:.1f} PB"


def format_speed(value):
    return format_bytes(value) + "/s"


def format_duration(delta):
    total = int(delta.total_seconds())
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)

    if days:
        return f"{days}d {hours:02d}:{minutes:02d}:{seconds:02d}"

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def format_battery(battery):
    if not battery:
        return "Sem bateria"

    if battery["charging"]:
        state = "carregando"
    elif battery["plugged"]:
        state = "na tomada"
    else:
        state = "usando bateria"

    return f"{battery['percent']}%  ({state})"


def draw_bar(canvas, percent, color):
    canvas.delete("all")

    if percent is None:
        return

    width = canvas.winfo_width()
    height = canvas.winfo_height()
    canvas.create_rectangle(
        0, 0, width * max(0, min(100, percent)) / 100, height,
        fill=color, width=0
    )


# ==============================
# COMPONENTES VISUAIS
# ==============================

class StatCard(tk.Frame):
    """Cartão com título, valor grande, detalhe e barra de uso."""

    def __init__(self, parent, title, color):
        super().__init__(
            parent, bg=PANEL,
            highlightbackground=BORDER, highlightthickness=1
        )

        self.color = color
        self.percent = None
        self.bar_color = color

        tk.Label(
            self, text=title, bg=PANEL, fg=MUTED,
            font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", padx=16, pady=(14, 4))

        self.value = tk.Label(
            self, text="--", bg=PANEL, fg=color,
            font=("Segoe UI", 24, "bold")
        )
        self.value.pack(anchor="w", padx=16)

        self.detail = tk.Label(
            self, text="Aguardando dados...", bg=PANEL, fg=MUTED,
            font=("Segoe UI", 9)
        )
        self.detail.pack(anchor="w", padx=16, pady=(2, 8))

        self.bar = tk.Canvas(
            self, height=6, bg=PANEL2, highlightthickness=0
        )
        self.bar.pack(fill="x", padx=16, pady=(0, 16))
        self.bar.bind(
            "<Configure>",
            lambda e: draw_bar(self.bar, self.percent, self.bar_color)
        )

    def set(self, value, detail, percent=None, alert=False):
        color = RED if alert else self.color

        self.value.configure(text=value, fg=color)
        self.detail.configure(text=detail)
        self.configure(highlightbackground=RED if alert else BORDER)

        self.percent = percent
        self.bar_color = color
        draw_bar(self.bar, percent, color)


class LineChart(tk.Canvas):
    """Gráfico de linhas simples com escala fixa ou automática."""

    def __init__(self, parent, series, fixed_max=100, min_peak=1,
                 fmt=None, footer="", **kwargs):
        super().__init__(parent, bg=PANEL, highlightthickness=0, **kwargs)

        self.series = series          # lista de (nome, cor, deque)
        self.fixed_max = fixed_max
        self.min_peak = min_peak
        self.fmt = fmt or (lambda v: f"{v:.0f}")
        self.footer = footer

        self.bind("<Configure>", lambda e: self.redraw())

    def redraw(self):
        self.delete("all")

        width = self.winfo_width()
        height = self.winfo_height()

        if width < 140 or height < 90:
            return

        left, right = 62, width - 14
        top, bottom = 26, height - 24

        if self.fixed_max:
            peak = self.fixed_max
        else:
            highest = max((max(data) for _, _, data in self.series), default=0)
            peak = max(highest * 1.2, self.min_peak)

        for i in range(5):
            y = top + (bottom - top) * i / 4

            self.create_line(
                left, y, right, y, fill=BORDER, dash=(3, 5)
            )
            self.create_text(
                left - 8, y, text=self.fmt(peak * (1 - i / 4)),
                fill=MUTED, anchor="e", font=("Segoe UI", 8)
            )

        legend_x = left

        for name, color, data in self.series:
            current = data[-1] if data else 0

            item = self.create_text(
                legend_x, 5, text=f"● {name}  {self.fmt(current)}",
                fill=color, anchor="nw", font=("Segoe UI", 9, "bold")
            )
            bbox = self.bbox(item)
            legend_x = bbox[2] + 18

            count = len(data)

            if count < 2:
                continue

            points = []

            for index, value in enumerate(data):
                x = left + (right - left) * index / (count - 1)
                y = bottom - (bottom - top) * min(value, peak) / peak
                points.extend([x, y])

            self.create_line(*points, fill=color, width=2, smooth=True)

        if self.footer:
            self.create_text(
                left, height - 11, text=self.footer, fill=MUTED,
                anchor="w", font=("Segoe UI", 8)
            )


# ==============================
# APLICAÇÃO
# ==============================

class PCMonitor:

    def __init__(self, root):
        self.root = root
        self.root.title(f"PC Monitor {APP_VERSION} | Cyber Tech")
        self.root.geometry("1280x800")
        self.root.minsize(1100, 700)
        self.root.configure(bg=BG)

        self.settings = load_settings()
        self.root.attributes("-topmost", bool(self.settings["always_on_top"]))

        # históricos dos gráficos
        self.cpu_history = deque([0] * HISTORY, maxlen=HISTORY)
        self.ram_history = deque([0] * HISTORY, maxlen=HISTORY)
        self.down_history = deque([0] * HISTORY, maxlen=HISTORY)
        self.up_history = deque([0] * HISTORY, maxlen=HISTORY)
        self.ping_history = deque([0] * HISTORY, maxlen=HISTORY)

        # registro para exportação (última hora)
        self.history_log = deque(maxlen=3600)

        # estado
        self.prev_cpu = get_cpu_times()
        self.cpu_value = 0.0
        self.memory_data = get_memory()
        self.disk_data = None
        self.prev_net = None
        self.prev_net_time = 0
        self.down_speed = 0.0
        self.up_speed = 0.0
        self.total_down = 0
        self.total_up = 0
        self.session_start = time.time()
        self.sum_cpu = 0.0
        self.sum_ram = 0.0
        self.samples = 0
        self.peak_cpu = 0.0
        self.peak_ram = 0.0

        # dados da thread de fundo
        self.processes = []
        self.proc_stamp = 0
        self.rendered_stamp = -1
        self.drives = []
        self.drive_stamp = 0
        self.rendered_drive_stamp = -1
        self.ping_ms = None

        # alertas
        self.over_count = {"CPU": 0, "RAM": 0, "Disco": 0}
        self.last_alert = {}
        self.active_alerts = set()

        # tabela de processos
        self.sort_key = "memory"
        self.sort_reverse = True

        self.current_page = "dashboard"
        self.stop_event = threading.Event()

        self.create_styles()
        self.create_layout()

        self.worker = threading.Thread(target=self.worker_loop, daemon=True)
        self.worker.start()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.tick()

    # ==========================
    # ESTILOS
    # ==========================

    def create_styles(self):
        style = ttk.Style()
        style.theme_use("clam")

        style.configure(
            "Treeview",
            background=PANEL, foreground=WHITE, fieldbackground=PANEL,
            rowheight=30, borderwidth=0, font=("Segoe UI", 10)
        )
        style.configure(
            "Treeview.Heading",
            background=PANEL2, foreground=BLUE,
            font=("Segoe UI", 10, "bold"), borderwidth=0
        )
        style.map(
            "Treeview",
            background=[("selected", "#493275")],
            foreground=[("selected", WHITE)]
        )
        style.map("Treeview.Heading", background=[("active", BORDER)])

        style.configure(
            "Vertical.TScrollbar",
            background=PANEL2, troughcolor=PANEL,
            bordercolor=PANEL, arrowcolor=MUTED
        )

    # ==========================
    # LAYOUT PRINCIPAL
    # ==========================

    def create_layout(self):
        self.sidebar = tk.Frame(self.root, bg=PANEL, width=225)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        tk.Label(
            self.sidebar, text="◈ PC MONITOR", bg=PANEL, fg=ACCENT,
            font=("Segoe UI", 19, "bold")
        ).pack(pady=(32, 4), padx=20, anchor="w")

        tk.Label(
            self.sidebar, text="SYSTEM PERFORMANCE", bg=PANEL, fg=MUTED,
            font=("Segoe UI", 8, "bold")
        ).pack(padx=22, anchor="w")

        tk.Frame(self.sidebar, bg=BORDER, height=1).pack(
            fill="x", padx=20, pady=26
        )

        self.nav_buttons = {}

        self.create_nav_button("dashboard", "▦  Visão geral")
        self.create_nav_button("processes", "▤  Processos")
        self.create_nav_button("storage", "◉  Discos e rede")
        self.create_nav_button("system", "⚙  Sistema")
        self.create_nav_button("settings", "◆  Alertas e config.")

        self.status_label = tk.Label(
            self.sidebar, text="● SISTEMA ONLINE", bg=PANEL, fg=GREEN,
            font=("Segoe UI", 9, "bold")
        )
        self.status_label.pack(side="bottom", pady=22, padx=20, anchor="w")

        tk.Label(
            self.sidebar, text=f"v{APP_VERSION}  |  CYBER TECH", bg=PANEL,
            fg=MUTED, font=("Segoe UI", 8)
        ).pack(side="bottom", padx=20, anchor="w")

        self.content = tk.Frame(self.root, bg=BG)
        self.content.pack(
            side="right", fill="both", expand=True, padx=28, pady=22
        )

        self.pages = {}

        for key, builder in (
            ("dashboard", self.build_dashboard),
            ("processes", self.build_processes),
            ("storage", self.build_storage),
            ("system", self.build_system),
            ("settings", self.build_settings),
        ):
            page = tk.Frame(self.content, bg=BG)
            self.pages[key] = page
            builder(page)

        self.show_page("dashboard")

    def create_nav_button(self, key, text):
        button = tk.Button(
            self.sidebar, text=text, bg=PANEL, fg=MUTED,
            activebackground=PANEL2, activeforeground=WHITE,
            font=("Segoe UI", 11), relief="flat", bd=0, anchor="w",
            padx=22, pady=13, cursor="hand2",
            command=lambda: self.show_page(key)
        )
        button.pack(fill="x", padx=10, pady=2)
        self.nav_buttons[key] = button

    def show_page(self, page):
        self.current_page = page

        for widget in self.pages.values():
            widget.pack_forget()

        self.pages[page].pack(fill="both", expand=True)

        for key, button in self.nav_buttons.items():
            button.configure(
                bg=PANEL2 if key == page else PANEL,
                fg=WHITE if key == page else MUTED
            )

        if page == "processes":
            self.render_processes(force=True)
        elif page == "storage":
            self.render_drives(force=True)

    def page_title(self, parent, title, subtitle=""):
        tk.Label(
            parent, text=title, bg=BG, fg=WHITE,
            font=("Segoe UI", 24, "bold")
        ).pack(anchor="w")

        if subtitle:
            tk.Label(
                parent, text=subtitle, bg=BG, fg=MUTED,
                font=("Segoe UI", 10)
            ).pack(anchor="w", pady=(2, 0))

    def make_panel(self, parent, **kwargs):
        return tk.Frame(
            parent, bg=PANEL,
            highlightbackground=BORDER, highlightthickness=1, **kwargs
        )

    def make_button(self, parent, text, command, color=ACCENT, active="#7D43D9"):
        return tk.Button(
            parent, text=text, bg=color, fg=WHITE, activebackground=active,
            activeforeground=WHITE, relief="flat", bd=0, padx=14, pady=7,
            font=("Segoe UI", 10, "bold"), cursor="hand2", command=command
        )

    # ==========================
    # PÁGINA: VISÃO GERAL
    # ==========================

    def build_dashboard(self, page):
        header = tk.Frame(page, bg=BG)
        header.pack(fill="x", pady=(0, 16))

        left = tk.Frame(header, bg=BG)
        left.pack(side="left")

        self.page_title(left, "Visão geral")

        tk.Label(
            left, text=f"{platform.node()}  •  {platform.system()} {platform.release()}",
            bg=BG, fg=MUTED, font=("Segoe UI", 10)
        ).pack(anchor="w", pady=(2, 0))

        self.header_info = tk.Label(
            header, text="", bg=BG, fg=BLUE, font=("Segoe UI", 10, "bold"),
            justify="right"
        )
        self.header_info.pack(side="right", anchor="e")

        cards = tk.Frame(page, bg=BG)
        cards.pack(fill="x", pady=(0, 16))

        for i in range(4):
            cards.columnconfigure(i, weight=1, uniform="cards")

        self.cpu_card = StatCard(cards, "PROCESSADOR / CPU", ACCENT)
        self.ram_card = StatCard(cards, "MEMÓRIA RAM", BLUE)
        self.disk_card = StatCard(cards, f"ARMAZENAMENTO {SYSTEM_DRIVE[:2]}", GREEN)
        self.net_card = StatCard(cards, "REDE", ORANGE)

        for index, card in enumerate(
            (self.cpu_card, self.ram_card, self.disk_card, self.net_card)
        ):
            card.grid(
                row=0, column=index, sticky="nsew",
                padx=(0 if index == 0 else 6, 0 if index == 3 else 6)
            )

        middle = tk.Frame(page, bg=BG)
        middle.pack(fill="both", expand=True)

        charts = tk.Frame(middle, bg=BG)
        charts.pack(side="left", fill="both", expand=True, padx=(0, 10))

        cpu_panel = self.make_panel(charts)
        cpu_panel.pack(fill="both", expand=True, pady=(0, 10))

        title_row = tk.Frame(cpu_panel, bg=PANEL)
        title_row.pack(fill="x", padx=16, pady=(12, 0))

        tk.Label(
            title_row, text="DESEMPENHO EM TEMPO REAL", bg=PANEL, fg=WHITE,
            font=("Segoe UI", 11, "bold")
        ).pack(side="left")

        self.stats_label = tk.Label(
            title_row, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 9)
        )
        self.stats_label.pack(side="right")

        self.chart = LineChart(
            cpu_panel,
            [("CPU", ACCENT, self.cpu_history), ("RAM", BLUE, self.ram_history)],
            fixed_max=100, fmt=lambda v: f"{v:.0f}%",
            footer=f"{HISTORY} amostras de histórico", height=170
        )
        self.chart.pack(fill="both", expand=True, padx=8, pady=8)

        net_panel = self.make_panel(charts)
        net_panel.pack(fill="both", expand=True)

        tk.Label(
            net_panel, text="TRÁFEGO DE REDE", bg=PANEL, fg=WHITE,
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", padx=16, pady=(12, 0))

        self.net_chart = LineChart(
            net_panel,
            [("Download", GREEN, self.down_history),
             ("Upload", ORANGE, self.up_history)],
            fixed_max=None, min_peak=10 * 1024, fmt=format_speed,
            height=140
        )
        self.net_chart.pack(fill="both", expand=True, padx=8, pady=8)

        process_panel = self.make_panel(middle, width=290)
        process_panel.pack(side="right", fill="y")
        process_panel.pack_propagate(False)

        tk.Label(
            process_panel, text="TOP PROCESSOS (MEMÓRIA)", bg=PANEL, fg=WHITE,
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", padx=15, pady=14)

        self.top_names = []
        self.top_values = []

        for _ in range(8):
            name = tk.Label(
                process_panel, text="", bg=PANEL, fg=WHITE,
                font=("Segoe UI", 9)
            )
            name.pack(anchor="w", padx=15, pady=(6, 0))

            value = tk.Label(
                process_panel, text="", bg=PANEL, fg=BLUE,
                font=("Segoe UI", 9, "bold")
            )
            value.pack(anchor="w", padx=15)

            self.top_names.append(name)
            self.top_values.append(value)

        footer = tk.Frame(page, bg=BG)
        footer.pack(fill="x", pady=(10, 0))

        self.clock_label = tk.Label(
            footer, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9)
        )
        self.clock_label.pack(side="left")

    # ==========================
    # PÁGINA: PROCESSOS
    # ==========================

    def build_processes(self, page):
        self.page_title(
            page, "Gerenciador de processos",
            "Processos ativos identificados pelo Windows"
        )

        self.process_count = tk.Label(
            page, text="", bg=BG, fg=BLUE, font=("Segoe UI", 10)
        )
        self.process_count.pack(anchor="w", pady=(10, 8))

        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 10))

        tk.Label(
            toolbar, text="Filtrar:", bg=BG, fg=MUTED, font=("Segoe UI", 10)
        ).pack(side="left")

        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *a: self.render_processes(force=True))

        tk.Entry(
            toolbar, textvariable=self.filter_var, bg=PANEL2, fg=WHITE,
            insertbackground=WHITE, relief="flat", font=("Segoe UI", 10),
            width=28
        ).pack(side="left", padx=(8, 18), ipady=4)

        self.group_var = tk.BooleanVar(value=False)
        self.pause_var = tk.BooleanVar(value=False)

        for text, var in (
            ("Agrupar por nome", self.group_var),
            ("Pausar atualização", self.pause_var),
        ):
            tk.Checkbutton(
                toolbar, text=text, variable=var, bg=BG, fg=WHITE,
                selectcolor=PANEL2, activebackground=BG,
                activeforeground=WHITE, font=("Segoe UI", 10),
                command=lambda: self.render_processes(force=True)
            ).pack(side="left", padx=(0, 14))

        table_frame = tk.Frame(page, bg=BG)
        table_frame.pack(fill="both", expand=True)

        columns = ("name", "pid", "memory")

        self.process_table = ttk.Treeview(
            table_frame, columns=columns, show="headings",
            selectmode="browse"
        )

        scrollbar = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.process_table.yview
        )
        self.process_table.configure(yscrollcommand=scrollbar.set)

        self.process_table.column("name", width=420)
        self.process_table.column("pid", width=140)
        self.process_table.column("memory", width=180)
        self.process_table.tag_configure("odd", background=PANEL2)

        self.process_table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.update_process_headings()

        buttons = tk.Frame(page, bg=BG)
        buttons.pack(fill="x", pady=(12, 0))

        self.make_button(
            buttons, "↻  ATUALIZAR", lambda: self.render_processes(force=True)
        ).pack(side="left")

        self.make_button(
            buttons, "⤓  EXPORTAR CSV", self.export_processes,
            color=PANEL2, active=BORDER
        ).pack(side="left", padx=10)

        self.make_button(
            buttons, "✕  ENCERRAR PROCESSO", self.kill_selected,
            color=RED, active="#D93E5D"
        ).pack(side="right")

    def update_process_headings(self):
        titles = {"name": "PROCESSO", "pid": "PID", "memory": "MEMÓRIA"}

        for key, title in titles.items():
            arrow = ""

            if key == self.sort_key:
                arrow = "  ▼" if self.sort_reverse else "  ▲"

            self.process_table.heading(
                key, text=title + arrow,
                command=lambda k=key: self.sort_by(k)
            )

    def sort_by(self, key):
        if self.sort_key == key:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_key = key
            self.sort_reverse = key == "memory"

        self.update_process_headings()
        self.render_processes(force=True)

    def visible_processes(self):
        processes = [dict(p) for p in self.processes]

        if self.group_var.get():
            groups = {}

            for process in processes:
                key = process["name"].lower()

                if key not in groups:
                    groups[key] = {
                        "name": process["name"], "pid": "",
                        "memory": 0, "count": 0
                    }

                groups[key]["memory"] += process["memory"]
                groups[key]["count"] += 1

            processes = list(groups.values())

        query = self.filter_var.get().strip().lower()

        if query:
            processes = [
                p for p in processes
                if query in p["name"].lower() or query == p["pid"]
            ]

        sorters = {
            "name": lambda p: p["name"].lower(),
            "pid": lambda p: int(p["pid"]) if p["pid"].isdigit() else 0,
            "memory": lambda p: p["memory"],
        }

        return sorted(
            processes, key=sorters[self.sort_key], reverse=self.sort_reverse
        )

    def render_processes(self, force=False):
        if not force:
            if self.pause_var.get() or self.proc_stamp == self.rendered_stamp:
                return

        self.rendered_stamp = self.proc_stamp

        processes = self.visible_processes()
        selected = set(self.process_table.selection())
        scroll = self.process_table.yview()[0]

        self.process_table.delete(*self.process_table.get_children())

        grouped = self.group_var.get()
        total_memory = 0

        for index, process in enumerate(processes):
            iid = process["name"] if grouped else process["pid"]
            total_memory += process["memory"]

            pid_text = (
                f"{process['count']} instância(s)" if grouped else process["pid"]
            )

            try:
                self.process_table.insert(
                    "", "end", iid=iid,
                    values=(
                        process["name"], pid_text,
                        format_bytes(process["memory"] * 1024)
                    ),
                    tags=("odd",) if index % 2 else ()
                )
            except tk.TclError:
                continue

            if iid in selected:
                self.process_table.selection_add(iid)

        self.process_table.yview_moveto(scroll)

        self.process_count.configure(
            text=(
                f"{len(processes)} processos  •  "
                f"memória somada: {format_bytes(total_memory * 1024)}"
            )
        )

    def kill_selected(self):
        selection = self.process_table.selection()

        if not selection:
            messagebox.showinfo("Encerrar processo", "Selecione um processo na lista.")
            return

        iid = selection[0]
        name = self.process_table.item(iid, "values")[0]

        if name.lower() in PROTECTED_PROCESSES:
            messagebox.showwarning(
                "Processo protegido",
                f"'{name}' é essencial para o Windows e não pode ser encerrado aqui."
            )
            return

        grouped = self.group_var.get()
        target = f"TODAS as instâncias de {name}" if grouped else f"{name} (PID {iid})"

        if not messagebox.askyesno(
            "Encerrar processo",
            f"Deseja realmente encerrar {target}?\n\n"
            "Dados não salvos podem ser perdidos."
        ):
            return

        command = (
            ["taskkill", "/F", "/IM", name] if grouped
            else ["taskkill", "/F", "/PID", iid]
        )

        try:
            result = subprocess.run(
                command, capture_output=True, text=True,
                encoding=OEM_ENCODING, errors="replace",
                timeout=8, creationflags=NO_WINDOW
            )
            message = (result.stdout or result.stderr).strip()

            if result.returncode == 0:
                messagebox.showinfo("Encerrar processo", message or "Processo encerrado.")
            else:
                messagebox.showerror(
                    "Não foi possível encerrar",
                    (message or "Erro desconhecido.")
                    + "\n\nDica: execute o programa como administrador."
                )
        except Exception as error:
            messagebox.showerror("Erro", str(error))

        self.processes = get_processes()
        self.proc_stamp = time.time()
        self.render_processes(force=True)

    def export_processes(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"processos_{datetime.now():%Y%m%d_%H%M%S}.csv"
        )

        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(["Processo", "PID", "Memória (KB)"])

                for process in self.visible_processes():
                    writer.writerow([
                        process["name"], process["pid"], process["memory"]
                    ])

            messagebox.showinfo("Exportar", "Lista de processos exportada.")
        except OSError as error:
            messagebox.showerror("Erro ao exportar", str(error))

    # ==========================
    # PÁGINA: DISCOS E REDE
    # ==========================

    def build_storage(self, page):
        self.page_title(
            page, "Discos e rede",
            "Todas as unidades do computador e o tráfego de rede"
        )

        tk.Label(
            page, text="UNIDADES", bg=BG, fg=ACCENT,
            font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(18, 6))

        self.drives_frame = tk.Frame(page, bg=BG)
        self.drives_frame.pack(fill="x")

        tk.Label(
            page, text="REDE", bg=BG, fg=ACCENT, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(20, 6))

        net_row = tk.Frame(page, bg=BG)
        net_row.pack(fill="both", expand=True)

        info = self.make_panel(net_row, width=300)
        info.pack(side="left", fill="y", padx=(0, 10))
        info.pack_propagate(False)

        self.net_labels = {}

        for key, title in (
            ("down", "DOWNLOAD ATUAL"),
            ("up", "UPLOAD ATUAL"),
            ("total_down", "RECEBIDO NA SESSÃO"),
            ("total_up", "ENVIADO NA SESSÃO"),
            ("ping", f"LATÊNCIA ({PING_HOST})"),
        ):
            tk.Label(
                info, text=title, bg=PANEL, fg=MUTED,
                font=("Segoe UI", 8, "bold")
            ).pack(anchor="w", padx=16, pady=(12, 0))

            label = tk.Label(
                info, text="--", bg=PANEL, fg=WHITE,
                font=("Segoe UI", 14, "bold")
            )
            label.pack(anchor="w", padx=16)
            self.net_labels[key] = label

        ping_panel = self.make_panel(net_row)
        ping_panel.pack(side="right", fill="both", expand=True)

        tk.Label(
            ping_panel, text="LATÊNCIA (ms)", bg=PANEL, fg=WHITE,
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", padx=16, pady=(12, 0))

        self.ping_chart = LineChart(
            ping_panel, [("Ping", BLUE, self.ping_history)],
            fixed_max=None, min_peak=50, fmt=lambda v: f"{v:.0f} ms"
        )
        self.ping_chart.pack(fill="both", expand=True, padx=8, pady=8)

    def render_drives(self, force=False):
        if not force and self.drive_stamp == self.rendered_drive_stamp:
            return

        self.rendered_drive_stamp = self.drive_stamp

        for widget in self.drives_frame.winfo_children():
            widget.destroy()

        if not self.drives:
            tk.Label(
                self.drives_frame, text="Lendo unidades...", bg=BG, fg=MUTED,
                font=("Segoe UI", 10)
            ).pack(anchor="w")
            return

        for drive in self.drives:
            alert = drive["percent"] >= self.settings["disk_alert"]
            color = RED if alert else GREEN

            row = self.make_panel(self.drives_frame)
            row.pack(fill="x", pady=4)

            top = tk.Frame(row, bg=PANEL)
            top.pack(fill="x", padx=16, pady=(10, 4))

            tk.Label(
                top, text=f"{drive['path'][:2]}  ({drive['kind']})",
                bg=PANEL, fg=WHITE, font=("Segoe UI", 11, "bold")
            ).pack(side="left")

            tk.Label(
                top,
                text=(
                    f"{format_bytes(drive['free'])} livres de "
                    f"{format_bytes(drive['total'])}   •   {drive['percent']:.1f}%"
                ),
                bg=PANEL, fg=MUTED, font=("Segoe UI", 9)
            ).pack(side="right")

            bar = tk.Canvas(row, height=8, bg=PANEL2, highlightthickness=0)
            bar.pack(fill="x", padx=16, pady=(0, 12))
            bar.bind(
                "<Configure>",
                lambda e, c=bar, p=drive["percent"], col=color: draw_bar(c, p, col)
            )

    # ==========================
    # PÁGINA: SISTEMA
    # ==========================

    def system_info(self):
        memory = self.memory_data or get_memory() or {"total": 0}
        boot = datetime.now() - get_uptime()

        return [
            ("COMPUTADOR", platform.node()),
            ("USUÁRIO", os.environ.get("USERNAME", "Não identificado")),
            ("SISTEMA OPERACIONAL", f"{platform.system()} {platform.release()}  ({platform.version()})"),
            ("ARQUITETURA", platform.machine()),
            ("PROCESSADOR", get_cpu_name()),
            ("NÚCLEOS LÓGICOS", str(os.cpu_count() or "?")),
            ("MEMÓRIA RAM TOTAL", format_bytes(memory["total"])),
            ("INICIADO EM", boot.strftime("%d/%m/%Y  %H:%M:%S")),
            ("VERSÃO PYTHON", platform.python_version()),
            ("UNIDADE MONITORADA", SYSTEM_DRIVE),
        ]

    def build_system(self, page):
        self.page_title(page, "Informações do sistema")

        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="x", pady=(18, 0))
        grid.columnconfigure(0, weight=1, uniform="info")
        grid.columnconfigure(1, weight=1, uniform="info")

        self.info_items = self.system_info()
        self.dynamic_labels = {}

        items = list(self.info_items) + [
            ("TEMPO LIGADO", "--"),
            ("BATERIA", "--"),
        ]

        for index, (title, value) in enumerate(items):
            panel = self.make_panel(grid)
            panel.grid(
                row=index // 2, column=index % 2, sticky="nsew",
                padx=(0 if index % 2 == 0 else 6, 6 if index % 2 == 0 else 0),
                pady=5
            )

            tk.Label(
                panel, text=title, bg=PANEL, fg=ACCENT,
                font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", padx=16, pady=(10, 2))

            label = tk.Label(
                panel, text=value, bg=PANEL, fg=WHITE,
                font=("Segoe UI", 11), wraplength=420, justify="left"
            )
            label.pack(anchor="w", padx=16, pady=(0, 10))

            if title in ("TEMPO LIGADO", "BATERIA"):
                self.dynamic_labels[title] = label

        buttons = tk.Frame(page, bg=BG)
        buttons.pack(fill="x", pady=(14, 0))

        self.make_button(
            buttons, "⧉  COPIAR RELATÓRIO", self.copy_report
        ).pack(side="left")

        self.make_button(
            buttons, "⤓  SALVAR RELATÓRIO (.TXT)", self.save_report,
            color=PANEL2, active=BORDER
        ).pack(side="left", padx=10)

    def build_report(self):
        lines = [
            f"{APP_NAME} v{APP_VERSION} - Relatório do sistema",
            f"Gerado em: {datetime.now():%d/%m/%Y %H:%M:%S}",
            "=" * 50,
        ]

        for title, value in self.system_info():
            lines.append(f"{title}: {value}")

        lines.append(f"TEMPO LIGADO: {format_duration(get_uptime())}")
        lines.append(f"BATERIA: {format_battery(get_battery())}")
        lines.append("-" * 50)
        lines.append(f"CPU agora: {self.cpu_value:.1f}%")

        if self.memory_data:
            lines.append(
                f"RAM agora: {self.memory_data['percent']}%  "
                f"({format_bytes(self.memory_data['used'])} / "
                f"{format_bytes(self.memory_data['total'])})"
            )

        lines.append("-" * 50)
        lines.append("UNIDADES:")

        for drive in self.drives:
            lines.append(
                f"  {drive['path'][:2]} ({drive['kind']}): "
                f"{format_bytes(drive['used'])} usados de "
                f"{format_bytes(drive['total'])} ({drive['percent']:.1f}%)"
            )

        return "\n".join(lines)

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.build_report())
        messagebox.showinfo("Relatório", "Relatório copiado para a área de transferência.")

    def save_report(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Texto", "*.txt")],
            initialfile=f"relatorio_{datetime.now():%Y%m%d_%H%M%S}.txt"
        )

        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(self.build_report())

            messagebox.showinfo("Relatório", "Relatório salvo com sucesso.")
        except OSError as error:
            messagebox.showerror("Erro ao salvar", str(error))

    # ==========================
    # PÁGINA: ALERTAS E CONFIGURAÇÕES
    # ==========================

    def build_settings(self, page):
        self.page_title(
            page, "Alertas e configurações",
            "Os valores são salvos automaticamente neste computador"
        )

        panel = self.make_panel(page)
        panel.pack(fill="x", pady=(16, 12))

        self.setting_vars = {
            "cpu_alert": tk.IntVar(value=self.settings["cpu_alert"]),
            "ram_alert": tk.IntVar(value=self.settings["ram_alert"]),
            "disk_alert": tk.IntVar(value=self.settings["disk_alert"]),
            "interval": tk.IntVar(value=self.settings["interval"]),
        }
        self.top_var = tk.BooleanVar(value=self.settings["always_on_top"])
        self.sound_var = tk.BooleanVar(value=self.settings["sound"])

        fields = (
            ("Alerta de CPU (%)", "cpu_alert", 10, 100, 5),
            ("Alerta de RAM (%)", "ram_alert", 10, 100, 5),
            ("Alerta de disco (%)", "disk_alert", 10, 100, 5),
            ("Intervalo de atualização (ms)", "interval", 500, 5000, 250),
        )

        for row, (text, key, low, high, step) in enumerate(fields):
            tk.Label(
                panel, text=text, bg=PANEL, fg=WHITE, font=("Segoe UI", 10)
            ).grid(row=row, column=0, sticky="w", padx=16, pady=7)

            tk.Spinbox(
                panel, from_=low, to=high, increment=step,
                textvariable=self.setting_vars[key], width=8,
                bg=PANEL2, fg=WHITE, insertbackground=WHITE,
                buttonbackground=PANEL2, relief="flat",
                font=("Segoe UI", 10)
            ).grid(row=row, column=1, sticky="w", padx=16)

        for row, (text, var) in enumerate(
            (("Manter janela sempre no topo", self.top_var),
             ("Emitir som nos alertas", self.sound_var)),
            start=len(fields)
        ):
            tk.Checkbutton(
                panel, text=text, variable=var, bg=PANEL, fg=WHITE,
                selectcolor=PANEL2, activebackground=PANEL,
                activeforeground=WHITE, font=("Segoe UI", 10)
            ).grid(row=row, column=0, columnspan=2, sticky="w", padx=12, pady=4)

        buttons = tk.Frame(panel, bg=PANEL)
        buttons.grid(row=len(fields) + 2, column=0, columnspan=2,
                     sticky="w", padx=16, pady=(8, 14))

        self.make_button(
            buttons, "✓  SALVAR", self.apply_settings, color=GREEN,
            active="#27B07F"
        ).pack(side="left")

        self.make_button(
            buttons, "⤓  EXPORTAR HISTÓRICO (CSV)", self.export_history,
            color=PANEL2, active=BORDER
        ).pack(side="left", padx=10)

        header = tk.Frame(page, bg=BG)
        header.pack(fill="x")

        tk.Label(
            header, text="HISTÓRICO DE ALERTAS", bg=BG, fg=ACCENT,
            font=("Segoe UI", 10, "bold")
        ).pack(side="left")

        tk.Button(
            header, text="limpar", bg=BG, fg=MUTED, relief="flat", bd=0,
            activebackground=BG, activeforeground=WHITE, cursor="hand2",
            command=self.clear_alerts
        ).pack(side="right")

        frame = tk.Frame(page, bg=BG)
        frame.pack(fill="both", expand=True, pady=(6, 0))

        self.alert_table = ttk.Treeview(
            frame, columns=("time", "metric", "message"),
            show="headings", height=8
        )

        for key, title, width in (
            ("time", "HORÁRIO", 160),
            ("metric", "MÉTRICA", 100),
            ("message", "MENSAGEM", 500),
        ):
            self.alert_table.heading(key, text=title)
            self.alert_table.column(key, width=width)

        scrollbar = ttk.Scrollbar(
            frame, orient="vertical", command=self.alert_table.yview
        )
        self.alert_table.configure(yscrollcommand=scrollbar.set)
        self.alert_table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def apply_settings(self):
        try:
            for key, var in self.setting_vars.items():
                self.settings[key] = int(var.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Configurações", "Use apenas números válidos.")
            return

        for key in ("cpu_alert", "ram_alert", "disk_alert"):
            self.settings[key] = max(10, min(100, self.settings[key]))

        self.settings["interval"] = max(500, min(5000, self.settings["interval"]))
        self.settings["always_on_top"] = bool(self.top_var.get())
        self.settings["sound"] = bool(self.sound_var.get())

        self.root.attributes("-topmost", self.settings["always_on_top"])
        save_settings(self.settings)
        messagebox.showinfo("Configurações", "Configurações salvas.")

    def export_history(self):
        if not self.history_log:
            messagebox.showinfo("Exportar", "Ainda não há dados coletados.")
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"historico_{datetime.now():%Y%m%d_%H%M%S}.csv"
        )

        if not path:
            return

        def num(value):
            return f"{value:.1f}".replace(".", ",")

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow([
                    "Horário", "CPU (%)", "RAM (%)", "Disco (%)",
                    "Download (KB/s)", "Upload (KB/s)"
                ])

                for stamp, cpu, ram, disk, down, up in self.history_log:
                    writer.writerow([
                        stamp, num(cpu), num(ram), num(disk),
                        num(down / 1024), num(up / 1024)
                    ])

            messagebox.showinfo("Exportar", "Histórico exportado com sucesso.")
        except OSError as error:
            messagebox.showerror("Erro ao exportar", str(error))

    def clear_alerts(self):
        self.alert_table.delete(*self.alert_table.get_children())

    # ==========================
    # ALERTAS
    # ==========================

    def check_alerts(self, cpu, ram, disk):
        now = time.time()

        checks = (
            ("CPU", cpu, self.settings["cpu_alert"]),
            ("RAM", ram, self.settings["ram_alert"]),
            ("Disco", disk, self.settings["disk_alert"]),
        )

        self.active_alerts = set()

        for name, value, limit in checks:
            if value >= limit:
                self.over_count[name] += 1
                self.active_alerts.add(name)
            else:
                self.over_count[name] = 0

            # exige 3 leituras seguidas e espera 60 s entre avisos
            if (
                self.over_count[name] >= 3
                and now - self.last_alert.get(name, 0) > 60
            ):
                self.last_alert[name] = now

                self.alert_table.insert(
                    "", 0,
                    values=(
                        datetime.now().strftime("%d/%m/%Y %H:%M:%S"), name,
                        f"{name} em {value:.1f}% (limite: {limit}%)"
                    )
                )

                if self.settings["sound"]:
                    try:
                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                    except RuntimeError:
                        pass

        if self.active_alerts:
            self.status_label.configure(
                text="▲ ALERTA: " + ", ".join(sorted(self.active_alerts)),
                fg=RED
            )
        else:
            self.status_label.configure(text="● SISTEMA ONLINE", fg=GREEN)

    # ==========================
    # THREAD DE FUNDO
    # ==========================

    def worker_loop(self):
        last_processes = last_drives = last_ping = 0

        while not self.stop_event.is_set():
            now = time.time()

            if now - last_processes >= 3:
                self.processes = get_processes()
                self.proc_stamp = time.time()
                last_processes = now

            if now - last_drives >= 10:
                self.drives = get_drives()
                self.drive_stamp = time.time()
                last_drives = now

            if now - last_ping >= 5:
                self.ping_ms = get_ping()
                last_ping = now

            self.stop_event.wait(0.5)

    # ==========================
    # ATUALIZAÇÃO DOS DADOS
    # ==========================

    def sample(self):
        now = time.time()

        # CPU
        current_cpu = get_cpu_times()

        if current_cpu and self.prev_cpu:
            idle = current_cpu[0] - self.prev_cpu[0]
            total = (
                (current_cpu[1] - self.prev_cpu[1])
                + (current_cpu[2] - self.prev_cpu[2])
            )

            if total > 0:
                self.cpu_value = max(0, min(100, (1 - idle / total) * 100))

        self.prev_cpu = current_cpu

        # RAM e disco do sistema
        self.memory_data = get_memory() or self.memory_data
        self.disk_data = get_disk(SYSTEM_DRIVE) or self.disk_data

        # rede
        counters = get_net_counters()

        if counters is not None:
            if self.prev_net is not None and now > self.prev_net_time:
                elapsed = now - self.prev_net_time

                received = sum(
                    (counters[k][0] - self.prev_net[k][0]) % WRAP32
                    for k in counters if k in self.prev_net
                )
                sent = sum(
                    (counters[k][1] - self.prev_net[k][1]) % WRAP32
                    for k in counters if k in self.prev_net
                )

                self.down_speed = received / elapsed
                self.up_speed = sent / elapsed
                self.total_down += received
                self.total_up += sent

            self.prev_net = counters
            self.prev_net_time = now

        ram = self.memory_data["percent"] if self.memory_data else 0
        disk = self.disk_data["percent"] if self.disk_data else 0

        self.cpu_history.append(self.cpu_value)
        self.ram_history.append(ram)
        self.down_history.append(self.down_speed)
        self.up_history.append(self.up_speed)
        self.ping_history.append(self.ping_ms or 0)

        self.samples += 1
        self.sum_cpu += self.cpu_value
        self.sum_ram += ram
        self.peak_cpu = max(self.peak_cpu, self.cpu_value)
        self.peak_ram = max(self.peak_ram, ram)

        self.history_log.append((
            datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            self.cpu_value, ram, disk, self.down_speed, self.up_speed
        ))

        return ram, disk

    def update_dashboard(self, ram, disk):
        alert_cpu = self.cpu_value >= self.settings["cpu_alert"]
        alert_ram = ram >= self.settings["ram_alert"]
        alert_disk = disk >= self.settings["disk_alert"]

        self.cpu_card.set(
            f"{self.cpu_value:.1f}%",
            f"{os.cpu_count()} núcleos lógicos",
            self.cpu_value, alert_cpu
        )

        if self.memory_data:
            self.ram_card.set(
                f"{ram}%",
                f"{format_bytes(self.memory_data['used'])} / "
                f"{format_bytes(self.memory_data['total'])}",
                ram, alert_ram
            )

        if self.disk_data:
            self.disk_card.set(
                f"{disk:.1f}%",
                f"{format_bytes(self.disk_data['free'])} livres de "
                f"{format_bytes(self.disk_data['total'])}",
                disk, alert_disk
            )

        self.net_card.set(
            f"↓ {format_speed(self.down_speed)}",
            f"↑ {format_speed(self.up_speed)}",
            None
        )

        parts = [f"Ligado há {format_duration(get_uptime())}"]
        battery = get_battery()

        if battery:
            parts.append(f"Bateria: {format_battery(battery)}")

        if self.ping_ms is not None:
            parts.append(f"Ping: {self.ping_ms} ms")
        else:
            parts.append("Ping: sem resposta")

        self.header_info.configure(text="\n".join(parts))

        if self.samples:
            self.stats_label.configure(
                text=(
                    f"CPU média {self.sum_cpu / self.samples:.0f}% / pico "
                    f"{self.peak_cpu:.0f}%   •   RAM média "
                    f"{self.sum_ram / self.samples:.0f}% / pico {self.peak_ram:.0f}%"
                )
            )

        self.clock_label.configure(
            text=datetime.now().strftime("Última atualização: %d/%m/%Y  %H:%M:%S")
        )

        top = sorted(self.processes, key=lambda p: p["memory"], reverse=True)[:8]

        for index in range(8):
            if index < len(top):
                self.top_names[index].configure(text=top[index]["name"][:30])
                self.top_values[index].configure(
                    text=format_bytes(top[index]["memory"] * 1024)
                )
            else:
                self.top_names[index].configure(text="")
                self.top_values[index].configure(text="")

        self.chart.redraw()
        self.net_chart.redraw()

    def update_storage(self):
        self.render_drives()

        self.net_labels["down"].configure(text=format_speed(self.down_speed))
        self.net_labels["up"].configure(text=format_speed(self.up_speed))
        self.net_labels["total_down"].configure(text=format_bytes(self.total_down))
        self.net_labels["total_up"].configure(text=format_bytes(self.total_up))
        self.net_labels["ping"].configure(
            text=f"{self.ping_ms} ms" if self.ping_ms is not None else "sem resposta"
        )

        self.ping_chart.redraw()

    def tick(self):
        try:
            ram, disk = self.sample()
            self.check_alerts(self.cpu_value, ram, disk)

            if self.current_page == "dashboard":
                self.update_dashboard(ram, disk)

            elif self.current_page == "processes":
                self.render_processes()

            elif self.current_page == "storage":
                self.update_storage()

            elif self.current_page == "system":
                self.dynamic_labels["TEMPO LIGADO"].configure(
                    text=format_duration(get_uptime())
                )
                self.dynamic_labels["BATERIA"].configure(
                    text=format_battery(get_battery())
                )

        except Exception as error:
            print("Erro de monitoramento:", error)

        self.root.after(self.settings["interval"], self.tick)

    def on_close(self):
        self.stop_event.set()
        self.root.destroy()


# ==============================
# EXECUÇÃO
# ==============================

if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texto nítido em telas HiDPI
    except Exception:
        pass

    root = tk.Tk()
    app = PCMonitor(root)
    root.mainloop()