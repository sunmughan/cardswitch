#!/usr/bin/env python3
"""CardSwitch for Windows. One proper app, no script juggling.

Ek hi exe ke andar dono server chalte hain:
  remote Vulkan frame server, port 8770, protocol 3
  stream server, HTTP 8765 aur stream socket 8766
Window band karne par app tray me chala jata hai, server band nahi
hota. Watchdog har 5 second me dono server check karta hai, koi
gir jaye to wahi dobara chalu kar deta hai. Windows ke saath auto
start default on hai. Dusri copy khulne par pehli wali window
saamne aa jati hai, do app kabhi nahi chalte.
"""
import argparse
import ctypes
import os
import secrets
import socket
import sys
import threading
import time
import traceback
from collections import deque
from http.server import HTTPServer

import remote_server
import stream_server

APP_NAME = "CardSwitch"
REMOTE_PORT = 8770
STREAM_PORT = 8765
VERSION = "2.2.0"

LOG_LINES = deque(maxlen=300)
LOG_LOCK = threading.Lock()


def appdata_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, APP_NAME)
    os.makedirs(folder, exist_ok=True)
    return folder


def log(message):
    line = "%s  %s" % (time.strftime("%H:%M:%S"), message)
    with LOG_LOCK:
        LOG_LINES.append(line)
    try:
        with open(os.path.join(appdata_dir(), "cardswitch.log"),
                  "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def pair_code(forced=None):
    path = os.path.join(appdata_dir(), "pair-code.txt")
    if forced:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(forced)
        return forced
    try:
        saved = open(path, encoding="utf-8").read().strip()
        if len(saved) == 6 and saved.isdigit():
            return saved
    except Exception:
        pass
    code = "%06d" % secrets.randbelow(1000000)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(code)
    return code


def lan_address():
    try:
        return stream_server.lan_address()
    except Exception:
        return "127.0.0.1"


class RemoteServer:
    """8770 protocol 3 server apne thread me, watchdog ke saath."""

    def __init__(self, code):
        self.code = code
        self.svc = None
        self.httpd = None
        self.thread = None
        self.lock = threading.Lock()
        self.restarts = 0

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.svc = remote_server.Service(self.code)
            self.httpd = HTTPServer(("0.0.0.0", REMOTE_PORT),
                                    remote_server.handler_factory(self.svc))
            self.thread = threading.Thread(
                target=self._serve, daemon=True, name="remote-8770")
            self.thread.start()
            log("Remote server chalu, port %d, protocol %d"
                % (REMOTE_PORT, remote_server.PROTOCOL_VERSION))

    def _serve(self):
        try:
            self.httpd.serve_forever()
        except Exception:
            log("Remote server gira:\n" + traceback.format_exc())

    def alive(self):
        return bool(self.thread and self.thread.is_alive())

    def stop(self):
        with self.lock:
            httpd, self.httpd = self.httpd, None
            self.thread = None
        if httpd:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass

    def restart(self):
        self.restarts += 1
        log("Remote server dobara chalu ho raha hai, baar %d" % self.restarts)
        self.stop()
        time.sleep(1)
        self.start()

    @property
    def gpu_name(self):
        if self.svc and self.svc.renderer:
            return self.svc.renderer.name
        return "check ho raha hai"

    @property
    def frames(self):
        return self.svc.frames if self.svc else 0


class Servers:
    def __init__(self, code):
        self.code = code
        self.remote = RemoteServer(code)
        self.stream = stream_server.Service(port=STREAM_PORT, pair_code=code)
        self.want_running = True
        self._watchdog = None

    def start(self):
        self.want_running = True
        self.remote.start()
        if not self.stream.running:
            self.stream.start()
            log("Stream server chalu, port %d aur %d"
                % (STREAM_PORT, STREAM_PORT + 1))
        if not self._watchdog or not self._watchdog.is_alive():
            self._watchdog = threading.Thread(
                target=self._watch, daemon=True, name="watchdog")
            self._watchdog.start()

    def stop(self):
        self.want_running = False
        self.remote.stop()
        if self.stream.running:
            self.stream.stop()
        log("Dono server band kiye")

    def _port_open(self, port):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                return True
        except Exception:
            return False

    def _watch(self):
        misses = {"remote": 0, "stream": 0}
        while True:
            time.sleep(5)
            if not self.want_running:
                misses = {"remote": 0, "stream": 0}
                continue
            try:
                if not self.remote.alive() or not self._port_open(REMOTE_PORT):
                    misses["remote"] += 1
                else:
                    misses["remote"] = 0
                if misses["remote"] >= 2:
                    misses["remote"] = 0
                    self.remote.restart()
                if not self.stream.running or not self._port_open(STREAM_PORT):
                    misses["stream"] += 1
                else:
                    misses["stream"] = 0
                if misses["stream"] >= 2:
                    misses["stream"] = 0
                    log("Stream server dobara chalu ho raha hai")
                    try:
                        if self.stream.running:
                            self.stream.stop()
                    except Exception:
                        pass
                    time.sleep(1)
                    self.stream = stream_server.Service(
                        port=STREAM_PORT, pair_code=self.code)
                    self.stream.start()
            except Exception:
                log("Watchdog galti:\n" + traceback.format_exc())

    @property
    def running(self):
        return self.remote.alive() and self.stream.running

    @property
    def gpu_name(self):
        name = self.stream.gpu_name
        if name and "check" not in str(name):
            return name
        return self.remote.gpu_name

    @property
    def clients(self):
        try:
            return self.stream.stats.snapshot().get("clients", 0)
        except Exception:
            return 0


# ------------------------------------------------------------ Windows bits

def single_instance():
    """True agar ye pehli copy hai. Dusri copy window saamne laati hai."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "CardSwitchSingleInstance")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        hwnd = ctypes.windll.user32.FindWindowW(None, APP_NAME)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        return False
    return True


def set_autostart(enabled):
    if sys.platform != "win32":
        return
    import winreg
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0, winreg.KEY_SET_VALUE)
    if enabled:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ,
                          '"%s" --tray' % sys.executable)
    else:
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
    winreg.CloseKey(key)


def autostart_enabled():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run")
        winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ window

class Window:
    def __init__(self, servers, start_in_tray=False):
        import tkinter as tk
        self.tk = tk
        self.servers = servers
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("460x560")
        self.root.minsize(420, 520)
        self.root.configure(bg="#1b1b1b")
        self.root.protocol("WM_DELETE_WINDOW", self.hide)
        self.tray = None
        self._build()
        self._start_tray()
        self.tick()
        if start_in_tray:
            self.root.withdraw()

    def _label(self, text, size=11, color="#ffffff", bold=False):
        return self.tk.Label(
            self.root, text=text, bg="#1b1b1b", fg=color,
            font=("Segoe UI", size, "bold" if bold else "normal"),
            anchor="w", justify="left")

    def _build(self):
        tk = self.tk
        pad = {"padx": 20, "fill": "x"}
        self._label("CardSwitch", 22, bold=True).pack(pady=(18, 2), **pad)
        self._label("PC ka graphics card phone ke liye", 11,
                    "#9e9e9e").pack(pady=(0, 14), **pad)
        self.status = self._label("Chalu ho raha hai", 13, "#7ee787", True)
        self.status.pack(pady=(0, 10), **pad)
        self.info = self._label("", 12)
        self.info.pack(pady=(0, 14), **pad)

        row = tk.Frame(self.root, bg="#1b1b1b")
        row.pack(pady=(0, 10), **pad)
        self.toggle = tk.Button(
            row, text="Stop", width=12, height=2,
            bg="#ff7a00", fg="#1b1b1b", relief="flat",
            font=("Segoe UI", 12, "bold"), command=self.toggle_servers)
        self.toggle.pack(side="left", padx=(0, 10))
        tk.Button(
            row, text="Copy code", width=12, height=2,
            bg="#262626", fg="#ffffff", relief="flat",
            font=("Segoe UI", 12), command=self.copy_code).pack(side="left")

        self.auto = tk.BooleanVar(value=autostart_enabled())
        tk.Checkbutton(
            self.root, text="Windows ke saath chalu karo",
            variable=self.auto, bg="#1b1b1b", fg="#ffffff",
            selectcolor="#262626", activebackground="#1b1b1b",
            activeforeground="#ffffff", font=("Segoe UI", 11),
            command=lambda: set_autostart(self.auto.get())).pack(
                pady=(2, 12), **pad)

        self._label("Log", 11, "#9e9e9e", True).pack(**pad)
        self.log_box = tk.Text(
            self.root, height=10, bg="#111111", fg="#cccccc",
            relief="flat", font=("Consolas", 9), state="disabled")
        self.log_box.pack(pady=(4, 16), padx=20, fill="both", expand=True)

    def toggle_servers(self):
        if self.servers.want_running:
            threading.Thread(target=self.servers.stop, daemon=True).start()
        else:
            threading.Thread(target=self.servers.start, daemon=True).start()

    def copy_code(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.servers.code)
        log("Pair code copy hua")

    def tick(self):
        s = self.servers
        running = s.running
        self.status.configure(
            text="Chalu hai" if running else "Band hai",
            fg="#7ee787" if running else "#ff7a00")
        self.toggle.configure(text="Stop" if s.want_running else "Start")
        self.info.configure(text=(
            "Graphics card: %s\n"
            "Address: %s:%d\n"
            "Stream address: %s:%d\n"
            "Pair code: %s\n"
            "Phone jude: %d\n"
            "Frame bane: %d"
        ) % (s.gpu_name, lan_address(), REMOTE_PORT,
             lan_address(), STREAM_PORT + 1, s.code, s.clients,
             s.remote.frames))
        with LOG_LOCK:
            text = "\n".join(list(LOG_LINES)[-40:])
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.root.after(1000, self.tick)

    # tray ------------------------------------------------------------
    def _start_tray(self):
        try:
            import pystray
            from PIL import Image
            icon_path = os.path.join(
                getattr(sys, "_MEIPASS", os.path.dirname(
                    os.path.abspath(__file__))), "icon.png")
            image = Image.open(icon_path)
            menu = pystray.Menu(
                pystray.MenuItem("Open", lambda: self.root.after(0, self.show),
                                 default=True),
                pystray.MenuItem("Start", lambda: threading.Thread(
                    target=self.servers.start, daemon=True).start()),
                pystray.MenuItem("Stop", lambda: threading.Thread(
                    target=self.servers.stop, daemon=True).start()),
                pystray.MenuItem("Quit", lambda: self.root.after(0, self.quit)),
            )
            self.tray = pystray.Icon(APP_NAME, image, APP_NAME, menu)
            threading.Thread(target=self.tray.run, daemon=True,
                             name="tray").start()
        except Exception:
            log("Tray nahi bana:\n" + traceback.format_exc())

    def hide(self):
        self.root.withdraw()
        log("Window tray me gayi, server chalu hai")

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit(self):
        log("App band ho raha hai, Quit dabaya gaya")
        try:
            self.servers.stop()
        except Exception:
            pass
        if self.tray:
            self.tray.stop()
        self.root.destroy()
        os._exit(0)

    def run(self):
        self.root.mainloop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--headless", action="store_true",
                        help="window bina, sirf server, test ke liye")
    parser.add_argument("--tray", action="store_true",
                        help="tray me chalu ho, window chhupi rahe")
    parser.add_argument("--code", default=None,
                        help="pair code set karo aur save karo")
    args = parser.parse_args(argv)

    if not args.headless and not single_instance():
        return 0

    code = pair_code(args.code)
    servers = Servers(code)
    log("CardSwitch %s chalu, address %s, pair code %s"
        % (VERSION, lan_address(), code))
    servers.start()

    if args.headless:
        print("CardSwitch headless ready", flush=True)
        print("Remote: %s:%d" % (lan_address(), REMOTE_PORT), flush=True)
        print("Stream: %s:%d" % (lan_address(), STREAM_PORT), flush=True)
        print("Pair code:", code, flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            servers.stop()
        return 0

    if not autostart_enabled():
        try:
            set_autostart(True)
            log("Windows auto start on kiya")
        except Exception:
            log("Auto start nahi laga:\n" + traceback.format_exc())

    Window(servers, start_in_tray=args.tray).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
