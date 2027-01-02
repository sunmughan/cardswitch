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
VERSION = "2.3.0"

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

SHOW_EVENT = None
_MUTEX = None


def single_instance():
    """True agar ye pehli copy hai.

    Dusri copy named event set karti hai. Pehli copy ka waiter thread
    event pakad kar apni window deiconify karta hai. Withdrawn Tk
    window FindWindow se nahi uthti thi, isliye event wala rasta hai.
    """
    global SHOW_EVENT, _MUTEX
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.OpenEventW.restype = ctypes.c_void_p
    _MUTEX = kernel32.CreateMutexW(None, False, "CardSwitchSingleInstance")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        event = kernel32.OpenEventW(0x0002, False, "CardSwitchShowEvent")
        if event:
            kernel32.SetEvent(ctypes.c_void_p(event))
            kernel32.CloseHandle(ctypes.c_void_p(event))
        hwnd = ctypes.windll.user32.FindWindowW(None, APP_NAME)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        return False
    SHOW_EVENT = kernel32.CreateEventW(
        None, False, False, "CardSwitchShowEvent")
    return True


def watch_show_event(on_show):
    """Named event ka intezaar karo, signal mile to window dikhao."""
    if sys.platform != "win32" or not SHOW_EVENT:
        return
    kernel32 = ctypes.windll.kernel32

    def wait_loop():
        while True:
            result = kernel32.WaitForSingleObject(
                ctypes.c_void_p(SHOW_EVENT), 0xFFFFFFFF)
            if result != 0:  # WAIT_OBJECT_0 nahi to ruk jao
                return
            on_show()

    threading.Thread(target=wait_loop, daemon=True,
                     name="show-event").start()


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

BG = "#0b0e14"
CARD = "#141a26"
CARD_EDGE = "#232d42"
INK = "#f4f6fb"
MUTED = "#8b95ab"
ACCENT = "#ff7a00"
GREEN = "#34d399"
RED = "#f87171"
W, H = 480, 664


def _round(canvas, x1, y1, x2, y2, r, **kw):
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
              x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
              x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(points, smooth=True, **kw)


class Window:
    """Premium dark window. Kam text, bade visual hisse."""

    def __init__(self, servers, start_in_tray=False):
        import tkinter as tk
        self.tk = tk
        self.servers = servers
        self.log_open = False
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("%dx%d+1380+110" % (W, H))
        self.root.resizable(False, False)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.hide)
        try:
            icon = os.path.join(
                getattr(sys, "_MEIPASS", os.path.dirname(
                    os.path.abspath(__file__))), "icon.ico")
            self.root.iconbitmap(icon)
        except Exception:
            pass
        self.canvas = tk.Canvas(self.root, width=W, height=H, bg=BG,
                                highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.tray = None
        self._draw_static()
        self._build_controls()
        self._start_tray()
        watch_show_event(lambda: self.root.after(0, self.show))
        self.tick()
        if start_in_tray:
            self.root.withdraw()

    # drawing ---------------------------------------------------------
    def _text(self, x, y, text, size, color=INK, bold=False,
              anchor="nw", font="Segoe UI", tag=None):
        return self.canvas.create_text(
            x, y, text=text, anchor=anchor, fill=color,
            font=(font, size, "bold" if bold else "normal"),
            tags=tag or ())

    def _card(self, x1, y1, x2, y2):
        _round(self.canvas, x1, y1, x2, y2, 18,
               fill=CARD, outline=CARD_EDGE, width=1)

    def _draw_static(self):
        c = self.canvas
        # upar halki accent roshni
        for i in range(90):
            shade = "#%02x%02x%02x" % (11 + i // 6, 14 + i // 9, 20)
            c.create_line(0, i, W, i, fill=shade)
        # logo: gol chaukor me chip, icon exact centre
        _round(c, 28, 26, 76, 74, 14, fill=ACCENT, outline="")
        cx, cy = 52, 50
        c.create_rectangle(cx - 11, cy - 11, cx + 11, cy + 11,
                           outline="#14100a", width=3)
        c.create_rectangle(cx - 4, cy - 4, cx + 4, cy + 4, fill="#14100a",
                           outline="")
        for d in (-8, 0, 8):
            c.create_line(cx + d, cy - 17, cx + d, cy - 11,
                          fill="#14100a", width=3)
            c.create_line(cx + d, cy + 11, cx + d, cy + 17,
                          fill="#14100a", width=3)
            c.create_line(cx - 17, cy + d, cx - 11, cy + d,
                          fill="#14100a", width=3)
            c.create_line(cx + 11, cy + d, cx + 17, cy + d,
                          fill="#14100a", width=3)
        self._text(90, 32, "CardSwitch", 24, bold=True)
        self._text(91, 66, "PC GPU for your phone", 10, MUTED)
        # status pill
        _round(c, 356, 34, 452, 66, 16, fill="#10241b",
               outline="#1d4030", width=1, tags="pill")
        self.status_dot = c.create_oval(370, 44, 382, 56, fill=GREEN,
                                        outline="")
        self.status_text = self._text(390, 50, "Running", 11, GREEN,
                                      bold=True, anchor="w")

        # graphics card
        self._card(28, 96, 452, 196)
        self._text(52, 116, "GRAPHICS CARD", 9, MUTED, bold=True)
        self.gpu_text = self._text(52, 140, "", 19, bold=True)
        c.create_rectangle(52, 182, 116, 186, fill=ACCENT, outline="")

        # pair code
        self._card(28, 212, 452, 332)
        self._text(52, 230, "PAIR CODE", 9, MUTED, bold=True)
        spaced = " ".join(self.servers.code)
        self._text(240, 286, spaced, 40, bold=True, anchor="center",
                   font="Consolas")

        # phone aur frames
        self._card(28, 348, 232, 448)
        self._card(248, 348, 452, 448)
        self._text(52, 366, "PHONE", 9, MUTED, bold=True)
        self.phone_dot = c.create_oval(52, 396, 66, 410, fill=MUTED,
                                       outline="")
        self.phone_text = self._text(76, 403, "Waiting", 15, bold=True,
                                     anchor="w")
        self._text(272, 366, "FRAMES", 9, MUTED, bold=True)
        self.frames_text = self._text(272, 390, "0", 26, bold=True)

        # address ek line
        self._card(28, 464, 452, 522)
        self._text(52, 478, "ADDRESS", 9, MUTED, bold=True)
        self.address_text = self._text(52, 496, "", 12, font="Consolas")

        # log: sirf aakhri line, dabane par khulta hai
        self.log_line = self._text(28, 628, "", 9, MUTED)
        self._text(452, 640, "v" + VERSION, 9, MUTED, anchor="e")

    def _button(self, x, y, w, h, text, command, primary=False):
        btn = self.tk.Button(
            self.root, text=text, command=command, relief="flat",
            cursor="hand2", bd=0,
            bg=ACCENT if primary else "#1c2434",
            fg="#17110a" if primary else INK,
            activebackground="#ff8f2e" if primary else "#263149",
            activeforeground="#17110a" if primary else INK,
            font=("Segoe UI", 12, "bold" if primary else "normal"))
        self.canvas.create_window(x, y, window=btn, width=w, height=h,
                                  anchor="nw")
        return btn

    def _build_controls(self):
        self.toggle = self._button(28, 538, 204, 52, "Stop",
                                   self.toggle_servers, primary=True)
        self._button(248, 538, 204, 52, "Copy code", self.copy_code)
        self._button(368, 478, 64, 32, "Copy", self.copy_address)
        self.log_btn = self._button(28, 600, 64, 26, "Log",
                                    self.toggle_log)
        self.auto = self.tk.BooleanVar(value=autostart_enabled())
        chk = self.tk.Checkbutton(
            self.root, text="Auto start", variable=self.auto, bg=BG,
            fg=MUTED, selectcolor="#1c2434", activebackground=BG,
            activeforeground=INK, font=("Segoe UI", 10), bd=0,
            highlightthickness=0,
            command=lambda: set_autostart(self.auto.get()))
        self.canvas.create_window(452, 613, window=chk, anchor="e")
        self.log_box = self.tk.Text(
            self.root, bg="#0e131e", fg="#aeb8cc", relief="flat",
            font=("Consolas", 9), state="disabled", bd=0,
            highlightthickness=1, highlightbackground=CARD_EDGE)
        self.log_window = self.canvas.create_window(
            28, 600, window=self.log_box, width=424, height=0,
            anchor="nw", state="hidden")

    def toggle_log(self):
        self.log_open = not self.log_open
        if self.log_open:
            self.root.geometry("%dx%d" % (W, H + 150))
            self.canvas.configure(height=H + 150)
            self.canvas.itemconfigure(self.log_window, height=140,
                                      state="normal")
            self.canvas.coords(self.log_window, 28, H + 4)
        else:
            self.canvas.itemconfigure(self.log_window, height=0,
                                      state="hidden")
            self.canvas.configure(height=H)
            self.root.geometry("%dx%d" % (W, H))

    # actions ---------------------------------------------------------
    def toggle_servers(self):
        if self.servers.want_running:
            threading.Thread(target=self.servers.stop, daemon=True).start()
        else:
            threading.Thread(target=self.servers.start, daemon=True).start()

    def copy_code(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.servers.code)
        log("Pair code copy hua")

    def copy_address(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(
            "%s:%d" % (lan_address(), REMOTE_PORT))
        log("Address copy hua")

    def tick(self):
        s = self.servers
        running = s.running
        self.canvas.itemconfigure(
            self.status_dot, fill=GREEN if running else RED)
        self.canvas.itemconfigure(
            self.status_text,
            text="Running" if running else "Stopped",
            fill=GREEN if running else RED)
        self.toggle.configure(text="Stop" if s.want_running else "Start")
        gpu = str(s.gpu_name).replace("GPU ", "").strip()
        self.canvas.itemconfigure(self.gpu_text, text=gpu or "Checking")
        clients = s.clients
        self.canvas.itemconfigure(
            self.phone_dot, fill=GREEN if clients else MUTED)
        self.canvas.itemconfigure(
            self.phone_text,
            text="Connected" if clients else "Waiting")
        self.canvas.itemconfigure(self.frames_text,
                                  text="{:,}".format(s.remote.frames))
        self.canvas.itemconfigure(
            self.address_text,
            text="%s:%d" % (lan_address(), REMOTE_PORT))
        with LOG_LOCK:
            lines = list(LOG_LINES)
        last = lines[-1] if lines else ""
        self.canvas.itemconfigure(self.log_line, text=last[:64])
        if self.log_open:
            self.log_box.configure(state="normal")
            self.log_box.delete("1.0", "end")
            self.log_box.insert("end", "\n".join(lines[-30:]))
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
        self.root.attributes("-topmost", True)
        self.root.after(4000, lambda: self.root.attributes(
            "-topmost", False))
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
