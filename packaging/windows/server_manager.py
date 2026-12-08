"""SIGNMASTER Server Manager: a small Windows utility to control and inspect the server service.

Runs without the server's Python packages (standard library only) so it keeps working even if the
service is broken. Actions that change the service need administrator rights; the installer marks
the shortcut "Run as administrator".
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

SERVICE = "SIGNMASTER"
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
DATA_DIR = Path(os.environ.get("SIGNMASTER_DATA_DIR") or Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SIGNMASTER")
ENV_FILE = DATA_DIR / "signmaster.env"
CLI = APP_DIR / "signmaster.exe"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def run(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as exc:  # noqa: BLE001 - shown to the operator
        return 1, str(exc)


def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def write_env(values: dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


def port() -> int:
    try:
        return int(read_env().get("SIGNMASTER_PORT", "8080"))
    except ValueError:
        return 8080


def addresses() -> list[str]:
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 80))  # no packets are sent; picks the outbound interface
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def service_state() -> str:
    code, out = run(["sc", "query", SERVICE], 15)
    if code != 0:
        return "Not installed"
    for word in ("RUNNING", "STOPPED", "START_PENDING", "STOP_PENDING", "PAUSED"):
        if word in out:
            return {"RUNNING": "Running", "STOPPED": "Stopped", "START_PENDING": "Starting", "STOP_PENDING": "Stopping", "PAUSED": "Paused"}[word]
    return "Unknown"


def health() -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port()}/healthz", timeout=3) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001
        return None


class Manager(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("SIGNMASTER Server Manager")
        self.geometry("620x470")
        self.minsize(560, 420)
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        pad = {"padx": 14, "pady": 6}
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)
        self.status = tk.StringVar(value="Checking…")
        self.detail = tk.StringVar()
        self.urls = tk.StringVar()
        ttk.Label(frm, text="Server status", font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(frm, textvariable=self.status, font=("Segoe UI", 14, "bold")).grid(row=1, column=0, sticky="w", padx=14)
        ttk.Label(frm, textvariable=self.detail, foreground="#555").grid(row=2, column=0, sticky="w", padx=14)
        ttk.Label(frm, text="Players and browsers connect to", font=("Segoe UI", 10, "bold")).grid(row=3, column=0, sticky="w", **pad)
        ttk.Label(frm, textvariable=self.urls, font=("Consolas", 11), justify="left").grid(row=4, column=0, sticky="w", padx=14)
        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, sticky="w", **pad)
        for i, (label, fn) in enumerate([("Open dashboard", self.open_dashboard), ("Start", lambda: self.svc("start")),
                                         ("Stop", lambda: self.svc("stop")), ("Restart", self.restart)]):
            ttk.Button(btns, text=label, command=fn).grid(row=0, column=i, padx=(0, 8))
        tools = ttk.LabelFrame(frm, text="Maintenance", padding=10)
        tools.grid(row=6, column=0, sticky="we", **pad)
        actions = [("Back up now", self.backup), ("Change port…", self.change_port), ("Reset a password…", self.reset_password),
                   ("Run diagnostics", self.doctor), ("Open data folder", lambda: os.startfile(DATA_DIR)),  # type: ignore[attr-defined]
                   ("Open logs", lambda: os.startfile(DATA_DIR / "logs"))]  # type: ignore[attr-defined]
        for i, (label, fn) in enumerate(actions):
            ttk.Button(tools, text=label, command=fn).grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="we")
        self.out = tk.Text(frm, height=6, font=("Consolas", 9), wrap="word")
        self.out.grid(row=7, column=0, sticky="nsew", **pad)
        frm.rowconfigure(7, weight=1)
        frm.columnconfigure(0, weight=1)
        self.refresh()

    def log(self, text: str) -> None:
        self.out.insert("end", text.rstrip() + "\n")
        self.out.see("end")

    def background(self, fn, done=None) -> None:
        def work():
            result = fn()
            self.after(0, lambda: done(result) if done else None)
        threading.Thread(target=work, daemon=True).start()

    def refresh(self) -> None:
        def probe():
            return service_state(), health()

        def show(res):
            state, h = res
            self.status.set(f"{state}{' and responding' if h else ''}" if state == "Running" else state)
            self.detail.set(f"Version {h['version']}, data in {DATA_DIR}" if h else f"Data in {DATA_DIR}")
            ips = addresses() or ["localhost"]
            self.urls.set("\n".join(f"http://{ip}:{port()}" for ip in ips))
            self.after(5000, self.refresh)
        self.background(probe, show)

    def open_dashboard(self) -> None:
        webbrowser.open(f"http://localhost:{port()}/")

    def svc(self, action: str) -> None:
        self.log(f"{action.title()}ing service…")
        self.background(lambda: run(["sc", action, SERVICE], 60), lambda r: self.log(r[1] if r[0] else f"Service {action} requested."))

    def restart(self) -> None:
        def go():
            run(["sc", "stop", SERVICE], 60)
            for _ in range(30):
                if service_state() == "Stopped":
                    break
                threading.Event().wait(1)
            return run(["sc", "start", SERVICE], 60)
        self.log("Restarting service…")
        self.background(go, lambda r: self.log("Restart requested." if r[0] == 0 else r[1]))

    def backup(self) -> None:
        self.log("Creating backup (database and settings)…")
        self.background(lambda: run([str(CLI), "backup"], 600), lambda r: self.log(r[1] or ("Done" if r[0] == 0 else "Backup failed")))

    def doctor(self) -> None:
        self.background(lambda: run([str(CLI), "doctor"], 60), lambda r: self.log(r[1]))

    def change_port(self) -> None:
        new = simpledialog.askinteger("Change port", "New port for the dashboard and players:", initialvalue=port(), minvalue=1, maxvalue=65535, parent=self)
        if not new or new == port():
            return
        env = read_env()
        env["SIGNMASTER_PORT"] = str(new)
        write_env(env)
        run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=SIGNMASTER Server"], 30)
        run(["netsh", "advfirewall", "firewall", "add", "rule", "name=SIGNMASTER Server", "dir=in", "action=allow", "protocol=TCP", f"localport={new}"], 30)
        self.log(f"Port set to {new}. Players configured with the old address must be updated.")
        self.restart()

    def reset_password(self) -> None:
        user = simpledialog.askstring("Reset password", "Username:", parent=self)
        if not user:
            return
        pw = simpledialog.askstring("Reset password", f"New password for {user}:\n(10+ characters, upper and lower case and a number)", show="•", parent=self)
        if not pw:
            return
        code, out = run([str(CLI), "reset-password", user, "--password", pw], 60)
        (messagebox.showinfo if code == 0 else messagebox.showerror)("Reset password", out or ("Password changed" if code == 0 else "Failed"))


if __name__ == "__main__":
    Manager().mainloop()
