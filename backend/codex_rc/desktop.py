"""Windows control window for the Codex RC HTTPS service."""

import json
import sqlite3
import threading
import tkinter as tk
import webbrowser
import winreg
from contextlib import closing
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, messagebox, ttk

import win32api
import win32event
import winerror

from .desktop_service import DesktopSettings, run_service
from .platform import host

SETTINGS_KEY = r"Software\Codex RC\Desktop"
APP_MUTEX = r"Local\CodexRC.Desktop"


def load_settings():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SETTINGS_KEY) as key:
            raw, _ = winreg.QueryValueEx(key, "Settings")
        value = json.loads(raw)
        return DesktopSettings(Path(value["dataDir"]), value["port"], value["publicRegistration"])
    except FileNotFoundError:
        directory = host.default_state_directory()
        if not (directory / "central.sqlite3").is_file():
            directory = Path.home() / "codex-rc-data"
        return DesktopSettings(directory)


def save_settings(settings):
    value = json.dumps(
        {
            "dataDir": str(settings.data_dir),
            "port": settings.port,
            "publicRegistration": settings.public_registration,
        }
    )
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SETTINGS_KEY) as key:
        winreg.SetValueEx(key, "Settings", 0, winreg.REG_SZ, value)


class ControlWindow:
    def __init__(self, root):
        self.root = root
        self.events = Queue()
        self.stop_requested = threading.Event()
        self.worker = None
        self.exit_requested = False
        self.failed = False
        self.url = ""
        self.active_directory = None

        root.title("Codex RC · 服务控制台")
        root.minsize(560, 470)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        body = ttk.Frame(root, padding=22)
        body.grid(sticky="nsew")
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text="Codex RC", font=("Segoe UI", 20, "bold")).grid(sticky="w")
        self.status = tk.StringVar(root, "已停止")
        ttk.Label(body, textvariable=self.status).grid(sticky="w", pady=(4, 14))

        form = ttk.LabelFrame(body, text="服务设置", padding=12)
        form.grid(sticky="ew")
        form.columnconfigure(1, weight=1)
        self.directory = tk.StringVar(root)
        self.port = tk.StringVar(root, "6202")
        self.registration = tk.BooleanVar(root)
        ttk.Label(form, text="状态目录").grid(row=0, column=0, sticky="w", padx=(0, 12))
        directory = ttk.Entry(form, textvariable=self.directory)
        directory.grid(row=0, column=1, sticky="ew")
        browse = ttk.Button(form, text="浏览…", command=self.choose_directory)
        browse.grid(row=0, column=2, padx=(8, 0))
        ttk.Label(form, text="HTTPS 端口").grid(row=1, column=0, sticky="w", pady=8)
        port = ttk.Entry(form, width=12, textvariable=self.port)
        port.grid(row=1, column=1, sticky="w")
        registration = ttk.Checkbutton(form, text="允许普通账号自助注册", variable=self.registration)
        registration.grid(row=2, column=1, sticky="w")
        self.fields = (directory, browse, port, registration)

        actions = ttk.Frame(body)
        actions.grid(sticky="ew", pady=14)
        self.start_button = ttk.Button(actions, text="启动", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text="停止", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.open_button = ttk.Button(actions, text="打开网页", command=self.open_web, state="disabled")
        self.open_button.pack(side="left")

        self.access = tk.StringVar(root, "监听地址为本机回环。")
        ttk.Label(body, textvariable=self.access).grid(sticky="w")
        self.fingerprint = tk.StringVar(root)
        ttk.Label(body, textvariable=self.fingerprint, wraplength=495).grid(sticky="w", pady=(4, 4))
        self.detail = tk.StringVar(root)
        ttk.Label(body, textvariable=self.detail, wraplength=495).grid(sticky="w", pady=(2, 6))

        self.credentials = ttk.LabelFrame(body, text="首次登录 · admin", padding=10)
        self.credentials.grid(sticky="ew", pady=(4, 0))
        self.password = tk.StringVar(root)
        password_entry = ttk.Entry(self.credentials, textvariable=self.password, width=32, state="readonly")
        password_entry.pack(side="left")
        ttk.Button(self.credentials, text="清除显示", command=self.clear_password).pack(side="left", padx=8)
        self.credentials.grid_remove()

        try:
            settings = load_settings()
            self.directory.set(str(settings.data_dir))
            self.port.set(str(settings.port))
            self.registration.set(settings.public_registration)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.directory.set(str(Path.home() / "codex-rc-data"))
            self.detail.set(f"无法读取已保存的设置。{exc}")
        root.after(100, self.poll_events)

    def choose_directory(self):
        chosen = filedialog.askdirectory(
            parent=self.root,
            initialdir=str(Path(self.directory.get()).parent),
            title="选择现有 Codex RC 状态目录",
        )
        if chosen:
            self.directory.set(chosen)

    def start(self):
        if self.worker is not None and self.worker.is_alive():
            return
        try:
            settings = DesktopSettings(
                Path(self.directory.get().strip()), int(self.port.get()), self.registration.get()
            )
            save_settings(settings)
        except (OSError, ValueError) as exc:
            self.detail.set(str(exc))
            return

        if self.active_directory != settings.data_dir:
            self.clear_password()
        self.active_directory = settings.data_dir
        self.failed = False
        self.url = ""
        self.access.set(f"监听地址  {settings.url}")
        self.fingerprint.set("")
        self.detail.set("")
        self.status.set("正在启动…")
        self.set_busy(True)
        self.stop_requested.clear()
        self.worker = threading.Thread(target=self.serve, args=(settings,))
        self.worker.start()

    def serve(self, settings):
        def emit(kind, value):
            self.events.put((kind, value))

        try:
            run_service(settings, self.stop_requested, emit)
        except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
            emit("error", str(exc))
        except Exception as exc:
            emit("error", f"服务启动或运行异常（{type(exc).__name__}）。")
        finally:
            emit("stopped", "")

    def set_busy(self, busy):
        for item in (*self.fields, self.start_button):
            item.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")

    def stop(self):
        self.stop_requested.set()
        self.status.set("正在停止…")
        self.stop_button.configure(state="disabled")
        self.open_button.configure(state="disabled")

    def open_web(self):
        if self.url:
            webbrowser.open(self.url)

    def clear_password(self):
        self.password.set("")
        self.credentials.grid_remove()

    def close(self):
        if self.worker is not None and self.worker.is_alive():
            if messagebox.askyesno("退出控制台", "停止 Codex RC 服务并退出？", parent=self.root):
                self.exit_requested = True
                self.stop()
        else:
            self.clear_password()
            self.root.destroy()

    def poll_events(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if kind == "ready" and not self.stop_requested.is_set():
                self.url = value
                self.status.set("运行中")
                self.open_button.configure(state="normal")
            elif kind == "certificate":
                self.fingerprint.set(f"HTTPS 证书 SHA-256\n{value}")
            elif kind == "password":
                self.password.set(value)
                self.credentials.grid()
            elif kind == "error":
                self.failed = True
                self.detail.set(value)
            elif kind == "stopped":
                if self.exit_requested:
                    self.clear_password()
                    self.root.destroy()
                    return
                self.url = ""
                self.status.set("运行失败" if self.failed else "已停止")
                self.open_button.configure(state="disabled")
                self.set_busy(False)
        self.root.after(100, self.poll_events)


def main():
    with closing(win32event.CreateMutex(None, False, APP_MUTEX)):
        already_open = win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS
        root = tk.Tk()
        if already_open:
            root.withdraw()
            messagebox.showinfo("Codex RC", "控制台已经打开。", parent=root)
            root.destroy()
            return
        ControlWindow(root)
        root.mainloop()
