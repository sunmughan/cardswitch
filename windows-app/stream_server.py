#!/usr/bin/env python3
"""
CardSwitch for Windows.

The phone sends scene parameters. This PC renders the scene on the
graphics card through OpenGL when moderngl can reach it. When the card
cannot be reached, a CPU fallback renders the same scene and the app
says so honestly, with gpu_real false in every answer.

Protocol: PROTOCOL.md v1, locked. HTTP on port 8765, 6 digit pair
code in the X-Pair-Code header, health open, frame and stats paired.

Run normally:  python app.py
Test only:     python app.py --headless --port 8765 --code 123456
"""

import argparse
import io
import json
import math
import os
import queue
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8765
ALLOWED_WIDTHS = (480, 720, 960)

# Astryx Neutral dark tokens from PROTOCOL.md.
BG = "#1b1b1b"
SURFACE = "#262626"
TEXT = "#ffffff"
SECONDARY = "#9e9e9e"
BORDER = "#323232"  # white at 10 percent over the background
ACCENT = "#6d9cfe"
CARD_RADIUS = 12
CARD_PADDING = 12
SCREEN_PADDING = 16
BUTTON_HEIGHT = 48

# Ek hi main button hai, ye uski do halat ke naam hain.
BUTTON_LABELS = ("Start", "Stop")

# ---------------------------------------------------------------- renderer
# Shader and scene reused from wireless-gpu-test/server.py.

FRAGMENT_SHADER = """
#version 330
uniform vec2  u_res;
uniform float u_ax;
uniform float u_ay;
uniform float u_zoom;
uniform float u_time;
out vec4 fragColor;

mat3 rotX(float a){ float c=cos(a), s=sin(a);
    return mat3(1,0,0, 0,c,-s, 0,s,c); }
mat3 rotY(float a){ float c=cos(a), s=sin(a);
    return mat3(c,0,s, 0,1,0, -s,0,c); }

float sdTorus(vec3 p, vec2 t){
    vec2 q = vec2(length(p.xz) - t.x, p.y);
    return length(q) - t.y;
}
float sdSphere(vec3 p, float r){ return length(p) - r; }
float sdBox(vec3 p, vec3 b){
    vec3 q = abs(p) - b;
    return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0);
}

float scene(vec3 p){
    mat3 m = rotY(u_ay) * rotX(u_ax);
    vec3 q = m * p;
    float d = sdTorus(q, vec2(1.05, 0.42));
    d = min(d, sdSphere(q + vec3(0.0, 0.0, 0.0), 0.55));
    float orbit = u_time * 0.7;
    vec3 moon = vec3(cos(orbit) * 1.9, sin(orbit * 1.3) * 0.55, sin(orbit) * 1.9);
    d = min(d, sdSphere(p - moon, 0.30));
    d = min(d, sdBox(q - vec3(0.0, -1.55, 0.0), vec3(1.6, 0.10, 1.6)));
    return d;
}

vec3 normalAt(vec3 p){
    float e = 0.0015;
    vec2 k = vec2(1.0, -1.0);
    return normalize(
        k.xyy * scene(p + k.xyy * e) +
        k.yyx * scene(p + k.yyx * e) +
        k.yxy * scene(p + k.yxy * e) +
        k.xxx * scene(p + k.xxx * e));
}

void main(){
    vec2 uv = (2.0 * gl_FragCoord.xy - u_res) / u_res.y;
    vec3 ro = vec3(0.0, 0.4, 4.6 / u_zoom);
    vec3 rd = normalize(vec3(uv, -1.7));
    vec3 col = vec3(0.035, 0.045, 0.075) + 0.05 * max(uv.y, 0.0);
    float t = 0.0;
    bool hit = false;
    for (int i = 0; i < 90; i++){
        vec3 p = ro + rd * t;
        float d = scene(p);
        if (d < 0.0012){ hit = true; break; }
        t += d * 0.92;
        if (t > 14.0) break;
    }
    if (hit){
        vec3 p = ro + rd * t;
        vec3 n = normalAt(p);
        vec3 lightDir = normalize(vec3(0.65, 0.85, 0.55));
        float diff = max(dot(n, lightDir), 0.0);
        float spec = pow(max(dot(reflect(-lightDir, n), -rd), 0.0), 42.0);
        float rim = pow(1.0 - max(dot(n, -rd), 0.0), 3.0);
        vec3 base = mix(vec3(0.10, 0.38, 0.85), vec3(0.98, 0.55, 0.10),
                        clamp(0.5 + 0.5 * sin(atan(p.y, p.x) * 3.0 + u_time), 0.0, 1.0));
        col = base * (0.22 + 0.95 * diff) + spec * 0.65 + rim * vec3(0.25, 0.45, 0.9);
        col = mix(col, vec3(0.035, 0.045, 0.075), 1.0 - exp(-0.028 * t * t));
    }
    fragColor = vec4(pow(col, vec3(0.85)), 1.0);
}
"""

VERTEX_SHADER = """
#version 330
in vec2 in_pos;
void main(){ gl_Position = vec4(in_pos, 0.0, 1.0); }
"""


class GpuRenderer:
    """Renders on the graphics card through OpenGL (moderngl)."""

    gpu_real = True

    def __init__(self):
        import moderngl

        self.ctx = moderngl.create_standalone_context(require=330)
        renderer = str(self.ctx.info.get("GL_RENDERER", "graphics card"))
        self.name = "GPU " + renderer
        self.prog = self.ctx.program(
            vertex_shader=VERTEX_SHADER, fragment_shader=FRAGMENT_SHADER
        )
        quad = self.ctx.buffer(
            data=struct.pack("8f", -1, -1, 1, -1, -1, 1, 1, 1)
        )
        self.vao = self.ctx.vertex_array(self.prog, [(quad, "2f", "in_pos")])
        self._fbo_cache = {}

    def render(self, width, height, ax, ay, zoom, t):
        key = (width, height)
        if key not in self._fbo_cache:
            tex = self.ctx.texture((width, height), 4)
            fbo = self.ctx.framebuffer(color_attachments=[tex])
            self._fbo_cache = {key: (tex, fbo)}
        tex, fbo = self._fbo_cache[key]
        fbo.use()
        self.ctx.viewport = (0, 0, width, height)
        self.prog["u_res"].value = (float(width), float(height))
        self.prog["u_ax"].value = float(ax)
        self.prog["u_ay"].value = float(ay)
        self.prog["u_zoom"].value = float(zoom)
        self.prog["u_time"].value = float(t)
        self.vao.render(mode=5)  # TRIANGLE_STRIP
        return fbo.read(components=3)  # rows bottom to top, RGB


class CpuRenderer:
    """Same scene on CPU with numpy. Honest fallback, slower."""

    gpu_real = False

    def __init__(self):
        import numpy  # noqa: F401

        self.name = "CPU fallback (graphics card not reached)"

    def render(self, width, height, ax, ay, zoom, t):
        import numpy as np

        w, h = width, height
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        uvx = (2.0 * xs - w) / h
        uvy = (h - 2.0 * ys) / h
        ro = np.array([0.0, 0.4, 4.6 / zoom], dtype=np.float32)
        rd = np.stack([uvx, uvy, np.full_like(uvx, -1.7)], axis=-1)
        rd /= np.linalg.norm(rd, axis=-1, keepdims=True)

        cx, sx = math.cos(ax), math.sin(ax)
        cy, sy = math.cos(ay), math.sin(ay)
        orbit = t * 0.7
        moon = np.array(
            [math.cos(orbit) * 1.9, math.sin(orbit * 1.3) * 0.55,
             math.sin(orbit) * 1.9], dtype=np.float32)

        def scene(p):
            q = p.copy()
            y1 = cx * q[..., 1] - sx * q[..., 2]
            z1 = sx * q[..., 1] + cx * q[..., 2]
            q[..., 1], q[..., 2] = y1, z1
            x2 = cy * q[..., 0] + sy * q[..., 2]
            z2 = -sy * q[..., 0] + cy * q[..., 2]
            q[..., 0], q[..., 2] = x2, z2
            ring = np.stack(
                [np.linalg.norm(q[..., [0, 2]], axis=-1) - 1.05, q[..., 1]],
                axis=-1)
            d = np.linalg.norm(ring, axis=-1) - 0.42
            d = np.minimum(d, np.linalg.norm(q, axis=-1) - 0.55)
            d = np.minimum(d, np.linalg.norm(p - moon, axis=-1) - 0.30)
            b = np.abs(q - np.array([0.0, -1.55, 0.0], np.float32)) - \
                np.array([1.6, 0.10, 1.6], np.float32)
            box = np.linalg.norm(np.maximum(b, 0), axis=-1) + np.minimum(
                np.max(b, axis=-1), 0)
            return np.minimum(d, box)

        dist = np.zeros((h, w), dtype=np.float32)
        alive = np.ones((h, w), dtype=bool)
        hit = np.zeros((h, w), dtype=bool)
        for _ in range(36):
            p = ro + rd * dist[..., None]
            d = scene(p)
            newly = alive & (d < 0.0015)
            hit |= newly
            alive &= ~newly
            dist = dist + np.where(alive, d * 0.92, 0)
            alive &= dist <= 14.0
            if not alive.any():
                break

        col = np.zeros((h, w, 3), dtype=np.float32)
        col[..., 0] = 0.035
        col[..., 1] = 0.045
        col[..., 2] = 0.075 + 0.05 * np.maximum(uvy, 0)

        if hit.any():
            p_all = ro + rd * dist[..., None]
            p = p_all[hit]
            e = 0.002
            grad = np.stack([
                scene(p + np.array([e, 0, 0], np.float32)) -
                scene(p - np.array([e, 0, 0], np.float32)),
                scene(p + np.array([0, e, 0], np.float32)) -
                scene(p - np.array([0, e, 0], np.float32)),
                scene(p + np.array([0, 0, e], np.float32)) -
                scene(p - np.array([0, 0, e], np.float32)),
            ], axis=-1)
            n = grad / (np.linalg.norm(grad, axis=-1, keepdims=True) + 1e-9)
            light = np.array([0.65, 0.85, 0.55], np.float32)
            light /= np.linalg.norm(light)
            diff = np.maximum(np.sum(n * light, axis=-1), 0)
            mixv = np.clip(
                0.5 + 0.5 * np.sin(np.arctan2(p[:, 1], p[:, 0]) * 3.0 + t),
                0, 1)
            base = (np.array([0.10, 0.38, 0.85], np.float32) * (1 - mixv[:, None])
                    + np.array([0.98, 0.55, 0.10], np.float32) * mixv[:, None])
            col[hit] = base * (0.22 + 0.95 * diff[:, None])

        col = np.power(np.clip(col, 0, 1), 0.85)
        img = (col * 255).astype(np.uint8)
        return img[::-1].tobytes()  # flip to bottom up like GL readback


def make_renderer():
    try:
        renderer = GpuRenderer()
        renderer.render(64, 64, 0.4, 0.6, 1.0, 0.0)  # prove it once
        return renderer
    except Exception as exc:
        print("GPU path not available:", exc, flush=True)
        print("Falling back to CPU rendering. The app will say so.",
              flush=True)
        return CpuRenderer()


def encode_jpeg(raw_bottom_up, width, height):
    from PIL import Image

    img = Image.frombytes("RGB", (width, height), raw_bottom_up)
    img = img.transpose(Image.FLIP_TOP_BOTTOM)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return buf.getvalue()


# ---------------------------------------------------------------- stream v2
# Lagatar TCP connection par frame dhakelna. HTTP wala raasta fallback hai.
# Header 22 byte: payload_len, type, keyframe, width, height, seq,
# render_ms, server_ms. Type 1 H264, type 2 JPEG, type 4 pong.
PACKET_HEADER = struct.Struct(">IBBHHIfI")
STREAM_PORT_OFFSET = 1


def flip_raw(raw, width, height):
    try:
        import numpy as np
        img = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
        return img[::-1].tobytes()
    except Exception:
        from PIL import Image
        img = Image.frombytes("RGB", (width, height), raw)
        return img.transpose(Image.FLIP_TOP_BOTTOM).tobytes()


def find_ffmpeg():
    return shutil.which("ffmpeg")


def ffmpeg_encoders(path):
    try:
        out = subprocess.run([path, "-hide_banner", "-encoders"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout
    except Exception:
        return ""


class H264Encoder:
    """ffmpeg pipe. Pehle card ka h264_amf, phir libx264."""

    def __init__(self, width, height, fps, on_packet):
        self.width = width
        self.height = height
        self.fps = fps
        self.on_packet = on_packet
        self.proc = None
        self.name = "jpeg"
        self.alive = False
        self._reader = None
        self._start()

    def _bitrate(self):
        base = {480: 6_000_000, 720: 12_000_000, 960: 20_000_000}
        rate = base.get(self.width, 12_000_000)
        return int(rate * max(0.25, min(1.0, self.fps / 120.0)))

    def _command(self, encoder):
        path = find_ffmpeg()
        if not path:
            return None
        cmd = [path, "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (self.width, self.height),
               "-r", str(self.fps), "-i", "-",
               "-an", "-c:v", encoder,
               "-b:v", str(self._bitrate()),
               "-maxrate", str(self._bitrate()),
               "-bufsize", str(self._bitrate() // 2),
               "-g", "120", "-bf", "0",
               "-pix_fmt", "yuv420p"]
        if encoder == "h264_amf":
            cmd += ["-usage", "ultralowlatency", "-quality", "speed",
                    "-rc", "cbr"]
        else:
            cmd += ["-preset", "ultrafast", "-tune", "zerolatency",
                    "-x264-params", "repeat-headers=1:sliced-threads=0"]
        cmd += ["-flush_packets", "1", "-f", "h264", "-"]
        return cmd

    def _start(self):
        path = find_ffmpeg()
        if not path:
            return
        listing = ffmpeg_encoders(path)
        for encoder in ("h264_amf", "libx264"):
            if encoder not in listing:
                continue
            try:
                proc = subprocess.Popen(
                    self._command(encoder),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL)
            except Exception:
                continue
            # Pehla frame aane par hi pakka hoga, abhi ummeed wala naam rakho.
            # Process turant mare to reader alive false kar dega aur
            # session JPEG fallback par chala jayega.
            self.proc = proc
            self.name = encoder
            self.alive = True
            self._reader = threading.Thread(target=self._read_loop,
                                            daemon=True)
            self._reader.start()
            return

    def _read_loop(self):
        buf = bytearray()
        try:
            while True:
                chunk = self.proc.stdout.read1(65536)
                if not chunk:
                    break
                buf += chunk
                while True:
                    first = buf.find(b"\x00\x00\x00\x01")
                    if first < 0:
                        break
                    second = buf.find(b"\x00\x00\x00\x01", first + 4)
                    if second < 0:
                        break
                    nal = bytes(buf[first:second])
                    del buf[:second]
                    if len(nal) > 4:
                        self.on_packet(nal)
        except Exception:
            pass
        self.alive = False

    def write(self, raw_top_down):
        if not self.alive or self.proc is None:
            return False
        try:
            self.proc.stdin.write(raw_top_down)
            self.proc.stdin.flush()
            return True
        except Exception:
            self.alive = False
            return False

    def close(self):
        self.alive = False
        if self.proc is not None:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


class StreamSession:
    def __init__(self, service, conn, addr):
        self.service = service
        self.conn = conn
        self.addr = addr
        self.send_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.yaw = 0.6
        self.pitch = 0.35
        self.zoom = 1.0
        self.width = 720
        self.fps = 120
        self.seq = 0
        self.render_ms = 0.0
        self.encoder = None
        self.closed = False
        self.started_at = time.monotonic()

    def send_packet(self, ptype, payload, keyframe=0):
        with self.send_lock:
            self.seq += 1
            header = PACKET_HEADER.pack(
                len(payload), ptype, keyframe, self.width,
                self.width * 3 // 4, self.seq, float(self.render_ms),
                int((time.monotonic() - self.started_at) * 1000) & 0xFFFFFFFF)
            self.conn.sendall(header + payload)

    def send_line(self, payload):
        self.conn.sendall((json.dumps(payload) + "\n").encode("utf-8"))

    def read_line(self, buf):
        while b"\n" not in buf:
            chunk = self.conn.recv(4096)
            if not chunk:
                return None, buf
            buf += chunk
            if len(buf) > 65536:
                return None, buf
        line, buf = buf.split(b"\n", 1)
        return line, buf

    def control_loop(self, buf):
        while not self.closed:
            try:
                line, buf = self.read_line(buf)
            except Exception:
                break
            if line is None:
                break
            try:
                msg = json.loads(line.decode("utf-8"))
            except Exception:
                continue
            if "ping" in msg:
                try:
                    self.send_packet(4, struct.pack(">Q", int(msg["ping"])))
                except Exception:
                    break
                continue
            with self.state_lock:
                if "yaw" in msg:
                    self.yaw = float(msg["yaw"])
                if "pitch" in msg:
                    self.pitch = max(-1.4, min(1.4, float(msg["pitch"])))
                if "zoom" in msg:
                    self.zoom = max(0.45, min(2.4, float(msg["zoom"])))
                if "w" in msg:
                    wanted = int(msg["w"])
                    self.width = min(ALLOWED_WIDTHS,
                                     key=lambda a: abs(a - wanted))
                if "fps" in msg:
                    self.fps = max(10, min(120, int(msg["fps"])))
        self.closed = True

    def on_nal(self, nal):
        nal_type = nal[4] & 0x1F if len(nal) > 4 else 0
        try:
            self.send_packet(1, nal, 1 if nal_type == 5 else 0)
            if nal_type in (1, 5):
                self.service.stats.record_frame(
                    self.render_ms, self.addr[0])
        except Exception:
            self.closed = True

    def run(self):
        self.conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.conn.settimeout(10)
        buf = b""
        try:
            line, buf = self.read_line(buf)
            if line is None:
                return
            hello = json.loads(line.decode("utf-8"))
            if not secrets.compare_digest(str(hello.get("code", "")),
                                          self.service.pair_code):
                time.sleep(0.25)
                self.send_line({"ok": False,
                                "error": "pair code galat hai"})
                return
            wanted = int(hello.get("w", 720))
            self.width = min(ALLOWED_WIDTHS,
                             key=lambda a: abs(a - wanted))
            self.fps = max(10, min(120, int(hello.get("fps", 120))))
        except Exception:
            return
        self.conn.settimeout(None)
        self.encoder = H264Encoder(self.width, self.width * 3 // 4,
                                   self.fps, self.on_nal)
        codec = "h264" if self.encoder.alive else "jpeg"
        self.service.encoder_name = self.encoder.name
        try:
            self.send_line({
                "ok": True, "codec": codec,
                "encoder": self.encoder.name,
                "gpu": self.service.gpu_name,
                "gpu_real": self.service.gpu_real,
                "w": self.width, "h": self.width * 3 // 4,
            })
        except Exception:
            self.encoder.close()
            return
        control = threading.Thread(target=self.control_loop, args=(buf,),
                                   daemon=True)
        control.start()
        self.frame_loop()
        self.closed = True
        if self.encoder:
            self.encoder.close()
        try:
            self.conn.close()
        except Exception:
            pass

    def frame_loop(self):
        next_at = time.monotonic()
        active_width = self.width
        active_fps = self.fps
        while not self.closed and self.service.running:
            with self.state_lock:
                yaw, pitch, zoom = self.yaw, self.pitch, self.zoom
                width, fps = self.width, self.fps
            if width != active_width or fps != active_fps:
                active_width, active_fps = width, fps
                if self.encoder:
                    self.encoder.close()
                self.encoder = H264Encoder(width, width * 3 // 4, fps,
                                           self.on_nal)
                self.service.encoder_name = self.encoder.name
            height = width * 3 // 4
            started = time.perf_counter()
            try:
                raw = self.service.worker.render(
                    width, height, pitch, yaw, zoom,
                    time.monotonic() - self.started_at)
            except Exception:
                time.sleep(0.05)
                continue
            self.render_ms = (time.perf_counter() - started) * 1000.0
            sent = False
            if self.encoder and self.encoder.alive:
                sent = self.encoder.write(flip_raw(raw, width, height))
            if not sent:
                # Hardware encoder na mile ya mare to JPEG packet fallback.
                if self.encoder and self.encoder.name != "jpeg":
                    self.service.encoder_name = "jpeg"
                try:
                    jpeg = encode_jpeg(raw, width, height)
                    self.send_packet(2, jpeg, 1)
                    self.service.stats.record_frame(
                        self.render_ms, self.addr[0])
                except Exception:
                    break
            # Frame pacing: target samay par agla frame, peeche pade to
            # purana samay chhod do, line kabhi mat banao.
            interval = 1.0 / max(10, fps)
            next_at += interval
            delay = next_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif delay < -interval * 2:
                next_at = time.monotonic()


class StreamServer(threading.Thread):
    def __init__(self, service):
        super().__init__(daemon=True, name="stream-server")
        self.service = service
        self.sock = None
        self.session = None

    def run(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", self.service.port + STREAM_PORT_OFFSET))
        self.sock.listen(2)
        self.sock.settimeout(1.0)
        while self.service.running:
            try:
                conn, addr = self.sock.accept()
            except socket.timeout:
                continue
            except Exception:
                break
            if self.session is not None:
                self.session.closed = True
                try:
                    self.session.conn.close()
                except Exception:
                    pass
            self.session = StreamSession(self.service, conn, addr)
            threading.Thread(target=self.session.run, daemon=True).start()
        try:
            self.sock.close()
        except Exception:
            pass

    def stop(self):
        if self.session is not None:
            self.session.closed = True
            try:
                self.session.conn.close()
            except Exception:
                pass
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass


# ---------------------------------------------------------------- service


class RenderWorker(threading.Thread):
    """One thread owns the renderer.

    An OpenGL context belongs to the thread that made it, so every
    frame is rendered here and handed back to the request thread.
    """

    def __init__(self):
        super().__init__(daemon=True, name="render-worker")
        self.jobs = queue.Queue()
        self.ready = threading.Event()
        self.renderer = None
        self.error = None

    @property
    def name(self):
        return self.renderer.name if self.renderer else "Checking GPU"

    @property
    def gpu_real(self):
        return bool(self.renderer and self.renderer.gpu_real)

    def run(self):
        try:
            self.renderer = make_renderer()
        except Exception as exc:  # even the CPU path failed
            self.error = exc
        self.ready.set()
        while True:
            job = self.jobs.get()
            if job is None:
                return
            params, done, box = job
            try:
                if self.renderer is None:
                    raise RuntimeError(str(self.error))
                box["raw"] = self.renderer.render(*params)
            except Exception as exc:
                box["error"] = exc
            done.set()

    def render(self, width, height, ax, ay, zoom, t):
        done = threading.Event()
        box = {}
        self.jobs.put(((width, height, ax, ay, zoom, t), done, box))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box["raw"]


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.frames = 0
            self.render_ms_total = 0.0
            self.frame_times = deque()
            self.clients = {}

    def record_frame(self, render_ms, client_ip):
        now = time.monotonic()
        with self.lock:
            self.frames += 1
            self.render_ms_total += render_ms
            self.frame_times.append(now)
            while self.frame_times and now - self.frame_times[0] > 5.0:
                self.frame_times.popleft()
            self.clients[client_ip] = now

    def touch_client(self, client_ip):
        with self.lock:
            self.clients[client_ip] = time.monotonic()

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            times = [t for t in self.frame_times if now - t <= 5.0]
            if len(times) >= 2 and now - times[-1] < 2.0:
                span = times[-1] - times[0]
                fps = (len(times) - 1) / span if span > 0 else 0.0
            else:
                fps = 0.0
            avg = (self.render_ms_total / self.frames) if self.frames else 0.0
            clients = sum(1 for seen in self.clients.values()
                          if now - seen <= 15.0)
            return {
                "fps": round(fps, 1),
                "frames": self.frames,
                "render_ms_avg": round(avg, 1),
                "clients": clients,
            }


def persistent_pair_code():
    """Pair code ek baar bane, phir hamesha wahi rahe.

    APPDATA CardSwitch folder me save hota hai taaki PC app restart
    par code na badle aur phone ka saved code kaam karta rahe.
    """
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "CardSwitch")
    path = os.path.join(folder, "pair-code.txt")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            saved = handle.read().strip()
        if len(saved) == 6 and saved.isdigit():
            return saved
    except Exception:
        pass
    code = "%06d" % secrets.randbelow(1000000)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(code)
    except Exception:
        pass
    return code


class Service:
    """Protocol v1 server plus the state the window shows."""

    def __init__(self, port=PORT, pair_code=None):
        self.port = port
        self.pair_code = pair_code or persistent_pair_code()
        self.worker = RenderWorker()
        self.stats = Stats()
        self.server = None
        self.server_thread = None
        self.stream = None
        self.encoder_name = "jpeg"
        self.lock = threading.Lock()

    @property
    def running(self):
        return self.server is not None

    @property
    def gpu_name(self):
        return self.worker.name

    @property
    def gpu_real(self):
        return self.worker.gpu_real

    def start_worker(self):
        if not self.worker.is_alive() and not self.worker.ready.is_set():
            self.worker.start()

    def start(self):
        with self.lock:
            if self.server is not None:
                return
            self.start_worker()
            self.worker.ready.wait(timeout=30)
            self.stats.reset()
            handler = self._handler_class()
            self.server = ThreadingHTTPServer(("0.0.0.0", self.port), handler)
            self.server.daemon_threads = True
            self.server_thread = threading.Thread(
                target=self.server.serve_forever, daemon=True,
                name="http-server")
            self.server_thread.start()
            self.stream = StreamServer(self)
            self.stream.start()

    def stop(self):
        with self.lock:
            server, self.server = self.server, None
        if self.stream is not None:
            self.stream.stop()
            self.stream = None
        if server is not None:
            server.shutdown()
            server.server_close()

    def _handler_class(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send_json(self, status, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _paired(self):
                given = self.headers.get("X-Pair-Code", "")
                return secrets.compare_digest(given, service.pair_code)

            def _reject(self):
                # Protocol: galat koshish par 250 ms ruk kar jawab do,
                # taaki koi code guess karne ki daud na laga sake.
                time.sleep(0.25)
                self._send_json(403, {"error": "pair code galat hai"})

            def do_GET(self):
                parsed = urlparse(self.path)
                path = parsed.path
                if path == "/health":
                    self._send_json(200, {
                        "app": "wireless-gpu",
                        "version": 1,
                        "gpu": service.gpu_name,
                        "gpu_real": service.gpu_real,
                        "pair_required": True,
                    })
                elif path == "/stats":
                    if not self._paired():
                        self._reject()
                        return
                    service.stats.touch_client(self.client_address[0])
                    snap = service.stats.snapshot()
                    self._send_json(200, {
                        "fps": snap["fps"],
                        "frames": snap["frames"],
                        "render_ms_avg": snap["render_ms_avg"],
                        "gpu": service.gpu_name,
                        "gpu_real": service.gpu_real,
                        "clients": snap["clients"],
                    })
                elif path == "/frame":
                    if not self._paired():
                        self._reject()
                        return
                    self._frame(parse_qs(parsed.query))
                else:
                    self._send_json(404, {"error": "not found"})

            def _frame(self, query):
                def number(key, default):
                    try:
                        return float(query.get(key, [default])[0])
                    except (TypeError, ValueError):
                        return float(default)

                yaw = number("yaw", 0.7)
                pitch = max(-1.4, min(1.4, number("pitch", 0.45)))
                zoom = max(0.45, min(2.4, number("zoom", 1.0)))
                t = number("t", time.monotonic())
                wanted = int(number("w", 720))
                width = min(ALLOWED_WIDTHS,
                            key=lambda allowed: abs(allowed - wanted))
                height = width * 3 // 4

                started = time.perf_counter()
                try:
                    raw = service.worker.render(
                        width, height, pitch, yaw, zoom, t)
                except Exception as exc:
                    self._send_json(500, {"error": "render failed: %s" % exc})
                    return
                render_ms = (time.perf_counter() - started) * 1000.0
                jpeg = encode_jpeg(raw, width, height)
                service.stats.record_frame(render_ms, self.client_address[0])

                gpu_header = service.gpu_name.encode(
                    "latin-1", "replace").decode("latin-1")
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.send_header("X-Render-Ms", "%.1f" % render_ms)
                self.send_header("X-Gpu", gpu_header)
                self.send_header("X-Frame-Bytes", str(len(jpeg)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(jpeg)

        return Handler


def lan_address():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


def cable_address():
    """USB tethering wale adapter ka IPv4, mile to.

    Tethering par PC ko phone se naya adapter aur naya IPv4 milta hai,
    wahi address phone me dalta hai. 127.0.0.1 sirf adb reverse par
    sahi hai, isliye wo yahan nahi aata, window use tab dikhati hai
    jab cable adapter ka koi address na mile.
    """
    wifi = lan_address()
    found = []
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None,
                                   socket.AF_INET)
    except Exception:
        infos = []
    for info in infos:
        ip = info[4][0]
        if ip.startswith("127.") or ip == wifi or ip in found:
            continue
        found.append(ip)
    for ip in found:
        if ip.startswith("192.168.42."):
            return ip
    return found[0] if found else None


# ---------------------------------------------------------------- window


def rounded_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    points = [
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class Window:
    """Design spec section 5. Ek main button, halat ke hisaab se badle.

    Window chaudaai 420, height content ke jod ke barabar, isliye neeche
    khaali jagah banti hi nahi. Rang sirf token wale hain. Accent sirf
    Start button aur Live dot par hai, pair code safed hai.
    """

    WIDTH = 420
    HEADER_H = 28
    GPU_CARD_H = 86
    PAIR_CARD_H = 82
    ADDRESS_CARD_H = 72
    STATS_H = 64
    BOTTOM_H = 16
    GAP = 12

    @classmethod
    def content_height(cls):
        blocks = (cls.HEADER_H + cls.GPU_CARD_H + cls.PAIR_CARD_H
                  + cls.ADDRESS_CARD_H + cls.STATS_H + BUTTON_HEIGHT
                  + cls.BOTTOM_H)
        return SCREEN_PADDING * 2 + blocks + cls.GAP * 6

    def __init__(self, service):
        import tkinter as tk
        from tkinter import font as tkfont

        self.tk = tk
        self.tkfont = tkfont
        self.service = service
        self.root = tk.Tk()
        self.root.title("CardSwitch")
        try:
            import os
            icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
            self.icon_image = tk.PhotoImage(file=icon_path)
            self.root.iconphoto(True, self.icon_image)
        except Exception:
            pass
        self.root.configure(bg=BG)
        height = self.content_height()
        self.root.geometry("%dx%d" % (self.WIDTH, height))
        self.root.minsize(self.WIDTH, height)
        self.root.maxsize(self.WIDTH, height)
        self.root.resizable(False, False)

        families = set(tkfont.families(self.root))
        self.family = "Figtree" if "Figtree" in families else "Segoe UI"

        self.canvas = tk.Canvas(
            self.root, bg=BG, highlightthickness=0,
            width=self.WIDTH, height=height)
        self.canvas.pack()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.button_box = None
        self.button_label = "Start"

        self.service.start_worker()
        self.draw()
        self.root.after(250, self.tick)

    def font(self, size, bold=False):
        return (self.family, size, "bold" if bold else "normal")

    def card(self, x1, y1, x2, y2):
        rounded_rect(self.canvas, x1, y1, x2, y2, CARD_RADIUS,
                     fill=SURFACE, outline=BORDER, width=1)

    def draw(self):
        canvas = self.canvas
        width = self.WIDTH
        pad = SCREEN_PADDING
        inner = width - pad * 2
        canvas.delete("all")
        running = self.service.running
        ready = self.service.worker.ready.is_set()

        # Header row, height 28. Title 20 left, status right.
        y = pad
        mid = y + self.HEADER_H / 2
        canvas.create_text(pad, mid, text="CardSwitch", fill=TEXT,
                           font=self.font(20, bold=True), anchor="w")
        status = "Live" if running else "Stopped"
        status_font = self.tkfont.Font(family=self.family, size=12)
        status_w = status_font.measure(status)
        canvas.create_text(width - pad, mid, text=status, fill=SECONDARY,
                           font=self.font(12), anchor="e")
        dot_cx = width - pad - status_w - 12
        canvas.create_oval(dot_cx - 4, mid - 4, dot_cx + 4, mid + 4,
                           fill=ACCENT if running else SECONDARY, outline="")
        y += self.HEADER_H + self.GAP

        # GPU card. Label, asal renderer naam 16, chhoti sach line.
        self.card(pad, y, pad + inner, y + self.GPU_CARD_H)
        x = pad + CARD_PADDING
        canvas.create_text(x, y + 20, text="GPU", fill=SECONDARY,
                           font=self.font(12), anchor="w")
        name_font = self.tkfont.Font(family=self.family, size=16,
                                     weight="bold")
        gpu_name = self.service.gpu_name
        room = inner - CARD_PADDING * 2
        while gpu_name and name_font.measure(gpu_name) > room:
            gpu_name = gpu_name[:-1]
        if gpu_name != self.service.gpu_name and len(gpu_name) > 3:
            gpu_name = gpu_name[:-3].rstrip() + "..."
        canvas.create_text(
            x, y + 43, text=gpu_name, fill=TEXT,
            font=self.font(16, bold=True), anchor="w")
        if not ready:
            gpu_line = "Checking GPU"
        elif self.service.gpu_real:
            gpu_line = "Real GPU, encoder " + self.service.encoder_name
        else:
            gpu_line = "CPU fallback will render"
        canvas.create_text(x, y + 66, text=gpu_line, fill=SECONDARY,
                           font=self.font(12), anchor="w")
        y += self.GPU_CARD_H + self.GAP

        # Pair card. Code 28 safed, beech me. Accent yahan nahi.
        self.card(pad, y, pad + inner, y + self.PAIR_CARD_H)
        canvas.create_text(width / 2, y + 20, text="Pair Code",
                           fill=SECONDARY, font=self.font(12), anchor="center")
        canvas.create_text(width / 2, y + 54, text=self.service.pair_code,
                           fill=TEXT, font=self.font(28, bold=True),
                           anchor="center")
        y += self.PAIR_CARD_H + self.GAP

        # Address card. Do line, har line 36, beech me halki border.
        self.card(pad, y, pad + inner, y + self.ADDRESS_CARD_H)
        wifi = "%s:%d" % (lan_address(), self.service.port + STREAM_PORT_OFFSET)
        cable_ip = cable_address()
        cable = "%s:%d" % (cable_ip or "127.0.0.1", self.service.port + STREAM_PORT_OFFSET)
        for index, (label, value) in enumerate(
                (("WiFi Address", wifi), ("Cable Address", cable))):
            line_mid = y + 18 + index * 36
            if index:
                canvas.create_line(pad + CARD_PADDING, y + 36,
                                   pad + inner - CARD_PADDING, y + 36,
                                   fill=BORDER, width=1)
            canvas.create_text(x, line_mid, text=label, fill=SECONDARY,
                               font=self.font(12), anchor="w")
            canvas.create_text(pad + inner - CARD_PADDING, line_mid,
                               text=value, fill=TEXT,
                               font=self.font(14, bold=True), anchor="e")
        y += self.ADDRESS_CARD_H + self.GAP

        # Stats row. Teen card height 64, label upar, number neeche,
        # samooh exact centre.
        snap = self.service.stats.snapshot()
        cards = [
            ("FPS", "%.1f" % snap["fps"], ""),
            ("Render", "%.1f" % snap["render_ms_avg"], "ms"),
            ("Frames", str(snap["frames"]), ""),
        ]
        card_width = (inner - self.GAP * 2) / 3
        for index, (label, value, unit) in enumerate(cards):
            x1 = pad + index * (card_width + self.GAP)
            x2 = x1 + card_width
            self.card(x1, y, x2, y + self.STATS_H)
            centre_x = (x1 + x2) / 2
            centre_y = y + self.STATS_H / 2
            canvas.create_text(centre_x, centre_y - 13, text=label,
                               fill=SECONDARY, font=self.font(12),
                               anchor="center")
            if unit:
                value_font = self.tkfont.Font(
                    family=self.family, size=16, weight="bold")
                unit_font = self.tkfont.Font(family=self.family, size=12)
                total = (value_font.measure(value) + 4
                         + unit_font.measure(unit))
                start = centre_x - total / 2
                canvas.create_text(start, centre_y + 13, text=value,
                                   fill=TEXT, font=self.font(16, bold=True),
                                   anchor="w")
                canvas.create_text(
                    start + value_font.measure(value) + 4, centre_y + 15,
                    text=unit, fill=SECONDARY, font=self.font(12),
                    anchor="w")
            else:
                canvas.create_text(centre_x, centre_y + 13, text=value,
                                   fill=TEXT, font=self.font(16, bold=True),
                                   anchor="center")
        y += self.STATS_H + self.GAP

        # Ek hi main button, poori chaudaai, height 48.
        # Band halat me Start accent bhara safed text ke saath.
        # Chalu halat me wahi button Stop, surface aur border ke saath.
        # GPU jaanch ke samay Start surface par secondary text me,
        # dabta nahi, koi dusra button nahi banta.
        self.button_label = "Stop" if running else "Start"
        if running:
            fill, ink, enabled = SURFACE, TEXT, True
        elif ready:
            fill, ink, enabled = ACCENT, TEXT, True
        else:
            fill, ink, enabled = SURFACE, SECONDARY, False
        rounded_rect(canvas, pad, y, pad + inner, y + BUTTON_HEIGHT,
                     CARD_RADIUS, fill=fill,
                     outline=ACCENT if fill == ACCENT else BORDER,
                     width=1, tags="main_button")
        canvas.create_text(width / 2, y + BUTTON_HEIGHT / 2,
                           text=self.button_label, fill=ink,
                           font=self.font(14, bold=True), anchor="center",
                           tags="main_button")
        self.button_box = (pad, y, pad + inner, y + BUTTON_HEIGHT)
        if enabled:
            canvas.tag_bind("main_button", "<Button-1>",
                            lambda event: self.press())
            canvas.tag_bind(
                "main_button", "<Enter>",
                lambda event: canvas.configure(cursor="hand2"))
            canvas.tag_bind(
                "main_button", "<Leave>",
                lambda event: canvas.configure(cursor=""))
        else:
            canvas.configure(cursor="")
        y += BUTTON_HEIGHT + self.GAP

        canvas.create_text(
            width / 2, y + self.BOTTOM_H / 2,
            text="Keep phone and PC on same WiFi",
            fill=SECONDARY, font=self.font(12), anchor="center")

    def press(self):
        if self.service.running:
            threading.Thread(target=self._stop, daemon=True).start()
        else:
            threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        try:
            self.service.start()
        except Exception as exc:
            print("Start failed:", exc, flush=True)
        self.root.after(0, self.draw)

    def _stop(self):
        self.service.stop()
        self.root.after(0, self.draw)

    def tick(self):
        self.draw()
        self.root.after(500, self.tick)

    def close(self):
        self.service.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ---------------------------------------------------------------- entry


def main(argv=None):
    parser = argparse.ArgumentParser(description="CardSwitch")
    parser.add_argument("--headless", action="store_true",
                        help="run the server without the window, for tests")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--code", default=None,
                        help="fixed pair code, for tests only")
    args = parser.parse_args(argv)

    service = Service(port=args.port, pair_code=args.code)

    if args.headless:
        service.start()
        print("CardSwitch headless", flush=True)
        print("Renderer:", service.gpu_name, flush=True)
        print("gpu_real:", service.gpu_real, flush=True)
        print("Address: %s:%d" % (lan_address(), service.port + STREAM_PORT_OFFSET), flush=True)
        print("Pair code:", service.pair_code, flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            service.stop()
        return 0

    Window(service).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
