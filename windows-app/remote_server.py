#!/usr/bin/env python3
"""CardSwitch Remote Vulkan prototype server (PC side).

The phone sends its own draw work: clear colour + triangles
(position + colour per vertex, like a Vulkan vertex buffer + draw call).
This server renders exactly that work. Nothing about the scene is
hardcoded here: change the vertices on the phone and the frame changes.

Protocol v3 (driver 2.1): ONE binary request per frame. v2.0 sent
every draw as its own cropped HTTP request and composited in the
driver with average vertex alpha, which killed FPS and broke vertex
colour and alpha gradients (the PPSSPP wave). Now all draws travel in
painter order in one /frame3 body, this server renders the whole
frame with real alpha blending and vertex interpolation, and returns
one frame, zlib compressed when the driver asks. Raw RGBA frame at
716x1600 is 4.6 MB; compressed UI frames are a fraction of that.

  POST /frame3   binary: header magic CSF3, version, w, h, clear
                 RGBA floats, draw count, vertex count; per draw
                 vertex count, blend mode, scissor, wrap, texture
                 id, then 12 byte vertices (pos int16 NDC, colour
                 RGBA bytes, uv int16). RGBA back, top-down,
                 zlib when X-Accept-Encoding: zlib. Missing texture
                 -> 409 with texture_id, never a fake frame.

Protocol v2 adds a texture cache so PPSSPP textures cross the network
once, not once per frame:

  GET  /health   gpu, gpu_real, protocol_version, texture cache count
  POST /draw     v1, unchanged: JSON verts pos2+color3, JPEG back
  POST /texture  binary RGBA (top-down rows), headers X-Texture-Id
                 (hex hash of the pixels), X-Width, X-Height.
                 Same id again -> cached:true, upload skipped.
  POST /draw2    JSON w,h,clear[3], verts pos2+color3+uv2 per vertex,
                 texture_id or null. Raw RGBA bytes back, top-down.
                 Texture not in cache -> 409, never a fake frame.

UV origin is top-left: uv (0,0) samples the first uploaded pixel,
uv (1,1) the last. Vertex colour multiplies the texture sample.

On Papa PC, moderngl reaches the RX 6500 XT through OpenGL and
gpu_real is true with the real renderer name. Where no GPU is
reachable, a CPU rasterizer runs and gpu_real is false. Honest always.

Run: python pc_server.py --port 8770 --code 123456
"""
import argparse, io, json, math, re, secrets, struct, threading, time, zlib
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer

PROTOCOL_VERSION = 3
MAX_TRIS = 20000
MAX_BODY = 4 * 1024 * 1024            # /draw, unchanged from v1
MAX_DRAW2_BODY = 16 * 1024 * 1024     # 7 floats per vertex in JSON
MAX_FRAME3_BODY = 16 * 1024 * 1024    # 12 bytes per vertex, binary
MAX_FRAME3_DRAWS = 4096
MAX_FRAME3_VERTS = 1000000
MAX_TEXTURE_BYTES = 16 * 1024 * 1024  # one texture, e.g. 2048x2048 RGBA
MAX_TEXTURE_DIM = 4096
MAX_CACHE_BYTES = 256 * 1024 * 1024   # whole texture cache, LRU eviction
MAX_CACHE_TEXTURES = 1024
MAX_GL_TEXTURES = 256                 # GPU-side copies, LRU released
TEXTURE_ID_RE = re.compile(r"^[0-9a-fA-F]{8,128}$")


def flip_rows_rgba(raw, w, h):
    """Bottom-up RGBA (OpenGL readback) -> top-down RGBA."""
    row = w * 4
    return b"".join(raw[i * row:(i + 1) * row] for i in range(h - 1, -1, -1))


class GpuRenderer:
    gpu_real = True
    def __init__(self):
        import moderngl
        self.mgl = moderngl
        self.ctx = moderngl.create_standalone_context(require=330)
        self.name = str(self.ctx.info.get("GL_RENDERER", "graphics card"))
        self.prog = self.ctx.program(
            vertex_shader="#version 330\nin vec2 in_pos; in vec3 in_col; out vec3 v_col;"
                          "void main(){gl_Position=vec4(in_pos,0.0,1.0); v_col=in_col;}",
            fragment_shader="#version 330\nin vec3 v_col; out vec4 f;"
                            "void main(){f=vec4(v_col,1.0);}")
        self.prog_tex = self.ctx.program(
            vertex_shader="#version 330\nin vec2 in_pos; in vec3 in_col; in vec2 in_uv;"
                          "out vec3 v_col; out vec2 v_uv;"
                          "void main(){gl_Position=vec4(in_pos,0.0,1.0);"
                          " v_col=in_col; v_uv=in_uv;}",
            fragment_shader="#version 330\nin vec3 v_col; in vec2 v_uv; out vec4 f;"
                            "uniform sampler2D tex;"
                            "void main(){f=vec4(v_col,1.0)*texture(tex,v_uv);}")
        self.prog_frame = self.ctx.program(
            vertex_shader="#version 330\nin vec2 in_pos; in vec4 in_col; in vec2 in_uv;"
                          "out vec4 v_col; out vec2 v_uv;"
                          "void main(){gl_Position=vec4(in_pos,0.0,1.0);"
                          " v_col=in_col; v_uv=in_uv;}",
            fragment_shader="#version 330\nin vec4 v_col; in vec2 v_uv; out vec4 f;"
                            "uniform sampler2D tex;"
                            "void main(){f=v_col*texture(tex,v_uv);}")
        # Uploaded rows are top-down and GL row 0 is v=0, so uv (0,0)
        # samples the first uploaded pixel: top-left origin, no flip.
        self._white = self.ctx.texture((1, 1), 4, data=b"\xff\xff\xff\xff")
        self._cache = {}
        self._gl_textures = OrderedDict()
    def _fbo(self, w, h):
        key = (w, h)
        if key not in self._cache:
            tex = self.ctx.texture((w, h), 4)
            self._cache = {key: (tex, self.ctx.framebuffer(color_attachments=[tex]))}
        return self._cache[key][1]
    def render(self, w, h, clear, verts):
        fbo = self._fbo(w, h)
        fbo.use(); self.ctx.viewport = (0, 0, w, h)
        self.ctx.clear(clear[0], clear[1], clear[2], 1.0)
        if verts:
            data = struct.pack("<%df" % len(verts), *verts)
            buf = self.ctx.buffer(data=data)
            vao = self.ctx.vertex_array(self.prog, [(buf, "2f 3f", "in_pos", "in_col")])
            vao.render(mode=4)  # TRIANGLES
            vao.release(); buf.release()
        return fbo.read(components=3)  # bottom-up RGB
    def _gl_texture(self, texture):
        tid, tw, th, data = texture
        gl_tex = self._gl_textures.get(tid)
        if gl_tex is not None:
            self._gl_textures.move_to_end(tid)
            return gl_tex
        gl_tex = self.ctx.texture((tw, th), 4, data=data)
        gl_tex.filter = (self.mgl.LINEAR, self.mgl.LINEAR)
        self._gl_textures[tid] = gl_tex
        while len(self._gl_textures) > MAX_GL_TEXTURES:
            _, old = self._gl_textures.popitem(last=False)
            old.release()
        return gl_tex
    def render2(self, w, h, clear, verts, texture):
        """verts: pos2 color3 uv2 per vertex. Returns top-down RGBA."""
        fbo = self._fbo(w, h)
        fbo.use(); self.ctx.viewport = (0, 0, w, h)
        self.ctx.clear(clear[0], clear[1], clear[2], 1.0)
        if verts:
            gl_tex = self._gl_texture(texture) if texture else self._white
            gl_tex.use(location=0)
            self.prog_tex["tex"].value = 0
            data = struct.pack("<%df" % len(verts), *verts)
            buf = self.ctx.buffer(data=data)
            vao = self.ctx.vertex_array(
                self.prog_tex, [(buf, "2f 3f 2f", "in_pos", "in_col", "in_uv")])
            vao.render(mode=4)  # TRIANGLES
            vao.release(); buf.release()
        return flip_rows_rgba(fbo.read(components=4), w, h)
    def render_frame(self, w, h, clear, draws):
        """Whole frame, painter order, real blending and vertex
        interpolation on the card. draws: dicts with verts float
        array Nx8 (x y r g b a u v), blend 0 opaque 1 normal
        2 additive, scissor (x,y,w,h) top-down pixels or None,
        texture tuple or None, wrap (u,v) Vulkan modes.
        Returns top-down RGBA. Swapchain is UNORM, so no sRGB
        conversion anywhere: values pass through exactly."""
        fbo = self._fbo(w, h)
        fbo.use(); self.ctx.viewport = (0, 0, w, h)
        self.ctx.disable(self.mgl.SCISSOR_TEST)
        self.ctx.clear(clear[0], clear[1], clear[2], clear[3])
        self.ctx.enable(self.mgl.SCISSOR_TEST)
        for d in draws:
            verts = d["verts"]
            if len(verts) == 0:
                continue
            sc = d["scissor"]
            if sc:
                sx, sy, sw, sh = sc
                self.ctx.scissor = (sx, h - (sy + sh), sw, sh)
            else:
                self.ctx.scissor = (0, 0, w, h)
            if d["blend"] == 0:
                self.ctx.disable(self.mgl.BLEND)
            else:
                self.ctx.enable(self.mgl.BLEND)
                if d["blend"] == 2:
                    self.ctx.blend_func = (self.mgl.SRC_ALPHA, self.mgl.ONE)
                else:
                    self.ctx.blend_func = (self.mgl.SRC_ALPHA,
                                           self.mgl.ONE_MINUS_SRC_ALPHA)
            gl_tex = self._gl_texture(d["texture"]) if d["texture"] else self._white
            gl_tex.repeat_x = d["wrap"][0] < 2
            gl_tex.repeat_y = d["wrap"][1] < 2
            gl_tex.use(location=0)
            self.prog_frame["tex"].value = 0
            data = verts.astype("<f4").tobytes()
            buf = self.ctx.buffer(data=data)
            vao = self.ctx.vertex_array(
                self.prog_frame, [(buf, "2f 4f 2f", "in_pos", "in_col", "in_uv")])
            vao.render(mode=4)
            vao.release(); buf.release()
        self.ctx.disable(self.mgl.BLEND)
        self.ctx.disable(self.mgl.SCISSOR_TEST)
        return flip_rows_rgba(fbo.read(components=4), w, h)


class CpuRenderer:
    gpu_real = False
    name = "CPU fallback (graphics card not reached)"
    def render(self, w, h, clear, verts):
        import numpy as np
        img = np.zeros((h, w, 3), np.float32)
        img[:] = clear
        for i in range(0, len(verts) - 14, 15):
            v = [verts[i + j * 5:i + j * 5 + 5] for j in range(3)]
            (x0, y0), (x1, y1), (x2, y2) = [(a[0], a[1]) for a in v]
            d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(d) < 1e-9: continue
            xa = max(0, int((min(x0, x1, x2) + 1) / 2 * w))
            xb = min(w, int((max(x0, x1, x2) + 1) / 2 * w) + 1)
            ya = max(0, int((1 - max(y0, y1, y2)) / 2 * h))
            yb = min(h, int((1 - min(y0, y1, y2)) / 2 * h) + 1)
            if xa >= xb or ya >= yb: continue
            ys, xs = np.mgrid[ya:yb, xa:xb].astype(np.float32)
            px = (xs + 0.5) / w * 2 - 1
            py = 1 - (ys + 0.5) / h * 2
            a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / d
            b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / d
            c = 1 - a - b
            m = (a >= 0) & (b >= 0) & (c >= 0)
            sub = img[ya:yb, xa:xb]
            for ch in range(3):
                sub[..., ch] = np.where(m, a * v[0][2 + ch] + b * v[1][2 + ch] + c * v[2][2 + ch], sub[..., ch])
        return (np.clip(img, 0, 1) * 255).astype(np.uint8)[::-1].tobytes()
    def render2(self, w, h, clear, verts, texture):
        """verts: pos2 color3 uv2 per vertex. Returns top-down RGBA.
        Real texture sampling (bilinear, clamped), colour multiplies."""
        import numpy as np
        img = np.zeros((h, w, 4), np.float32)
        img[..., :3] = clear
        img[..., 3] = 1.0
        tex = None
        if texture:
            _, tw, th, data = texture
            tex = np.frombuffer(data, np.uint8).reshape(th, tw, 4).astype(np.float32) / 255.0
        for i in range(0, len(verts) - 20, 21):
            v = [verts[i + j * 7:i + j * 7 + 7] for j in range(3)]
            (x0, y0), (x1, y1), (x2, y2) = [(a[0], a[1]) for a in v]
            d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(d) < 1e-9: continue
            xa = max(0, int((min(x0, x1, x2) + 1) / 2 * w))
            xb = min(w, int((max(x0, x1, x2) + 1) / 2 * w) + 1)
            ya = max(0, int((1 - max(y0, y1, y2)) / 2 * h))
            yb = min(h, int((1 - min(y0, y1, y2)) / 2 * h) + 1)
            if xa >= xb or ya >= yb: continue
            ys, xs = np.mgrid[ya:yb, xa:xb].astype(np.float32)
            px = (xs + 0.5) / w * 2 - 1
            py = 1 - (ys + 0.5) / h * 2
            a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / d
            b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / d
            c = 1 - a - b
            m = (a >= 0) & (b >= 0) & (c >= 0)
            if not m.any(): continue
            col = np.stack([a * v[0][2 + ch] + b * v[1][2 + ch] + c * v[2][2 + ch]
                            for ch in range(3)], axis=-1)
            if tex is not None:
                th, tw = tex.shape[:2]
                u = np.clip(a * v[0][5] + b * v[1][5] + c * v[2][5], 0, 1) * (tw - 1)
                vv = np.clip(a * v[0][6] + b * v[1][6] + c * v[2][6], 0, 1) * (th - 1)
                x0i = np.floor(u).astype(np.int32); y0i = np.floor(vv).astype(np.int32)
                x1i = np.minimum(x0i + 1, tw - 1); y1i = np.minimum(y0i + 1, th - 1)
                fx = (u - x0i)[..., None]; fy = (vv - y0i)[..., None]
                sample = (tex[y0i, x0i] * (1 - fx) * (1 - fy) + tex[y0i, x1i] * fx * (1 - fy)
                          + tex[y1i, x0i] * (1 - fx) * fy + tex[y1i, x1i] * fx * fy)
                rgba = np.concatenate([col * sample[..., :3], sample[..., 3:4]], axis=-1)
            else:
                rgba = np.concatenate([col, np.ones(col.shape[:2] + (1,), np.float32)], axis=-1)
            sub = img[ya:yb, xa:xb]
            img[ya:yb, xa:xb] = np.where(m[..., None], rgba, sub)
        return (np.clip(img, 0, 1) * 255).astype(np.uint8).tobytes()  # top-down
    def render_frame(self, w, h, clear, draws):
        """CPU twin of GpuRenderer.render_frame, same semantics:
        painter order, per vertex colour and alpha interpolation,
        bilinear texture, blend modes, scissor. Used in tests and
        where no card is reachable; gpu_real stays false."""
        import numpy as np
        img = np.zeros((h, w, 4), np.float32)
        img[:] = clear
        for d in draws:
            verts = d["verts"]
            tex = None
            if d["texture"]:
                _, tw, th, data = d["texture"]
                tex = np.frombuffer(data, np.uint8).reshape(th, tw, 4).astype(np.float32) / 255.0
            sc = d["scissor"]
            for i in range(0, len(verts) - 2, 3):
                v = verts[i:i + 3]
                (x0, y0), (x1, y1), (x2, y2) = v[:, :2]
                den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                if abs(den) < 1e-12:
                    continue
                xa = max(0, int((min(x0, x1, x2) + 1) / 2 * w))
                xb = min(w, int((max(x0, x1, x2) + 1) / 2 * w) + 1)
                ya = max(0, int((1 - max(y0, y1, y2)) / 2 * h))
                yb = min(h, int((1 - min(y0, y1, y2)) / 2 * h) + 1)
                if sc:
                    xa = max(xa, sc[0]); ya = max(ya, sc[1])
                    xb = min(xb, sc[0] + sc[2]); yb = min(yb, sc[1] + sc[3])
                if xa >= xb or ya >= yb:
                    continue
                ys, xs = np.mgrid[ya:yb, xa:xb].astype(np.float32)
                px = (xs + 0.5) / w * 2 - 1
                py = 1 - (ys + 0.5) / h * 2
                a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / den
                b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / den
                c = 1 - a - b
                m = (a >= 0) & (b >= 0) & (c >= 0)
                if not m.any():
                    continue
                wts = np.stack([a, b, c], axis=-1)
                src = np.einsum("ijk,kl->ijl", wts, v[:, 2:6])
                if tex is not None:
                    th, tw = tex.shape[:2]
                    uv = np.einsum("ijk,kl->ijl", wts, v[:, 6:8])
                    uu, vv = uv[..., 0], uv[..., 1]
                    uu = uu - np.floor(uu) if d["wrap"][0] < 2 else np.clip(uu, 0, 1)
                    vv = vv - np.floor(vv) if d["wrap"][1] < 2 else np.clip(vv, 0, 1)
                    u = uu * (tw - 1); vv2 = vv * (th - 1)
                    x0i = np.floor(u).astype(np.int32); y0i = np.floor(vv2).astype(np.int32)
                    x1i = np.minimum(x0i + 1, tw - 1); y1i = np.minimum(y0i + 1, th - 1)
                    fx = (u - x0i)[..., None]; fy = (vv2 - y0i)[..., None]
                    sample = (tex[y0i, x0i] * (1 - fx) * (1 - fy) + tex[y0i, x1i] * fx * (1 - fy)
                              + tex[y1i, x0i] * (1 - fx) * fy + tex[y1i, x1i] * fx * fy)
                    src = src * sample
                sub = img[ya:yb, xa:xb]
                if d["blend"] == 0:
                    out = src.copy(); out[..., 3] = 1.0
                elif d["blend"] == 2:
                    out = sub.copy()
                    out[..., :3] = sub[..., :3] + src[..., :3] * src[..., 3:4]
                    out[..., 3] = 1.0
                else:
                    out = sub.copy()
                    sa = src[..., 3:4]
                    out[..., :3] = src[..., :3] * sa + sub[..., :3] * (1 - sa)
                    out[..., 3] = sa[..., 0] + sub[..., 3] * (1 - sa[..., 0])
                img[ya:yb, xa:xb] = np.where(m[..., None], out, sub)
        return (np.clip(img, 0, 1) * 255).astype(np.uint8).tobytes()


def parse_frame3(raw):
    """Binary frame body -> (w, h, clear, draws) with texture ids
    unresolved, or raises ValueError. Vertex: pos int16 NDC x32767,
    colour RGBA bytes, uv int16 x8192. 12 bytes per vertex."""
    import numpy as np
    if len(raw) < 40 or raw[:4] != b"CSF3":
        raise ValueError("bad magic")
    ver, w, h = struct.unpack_from("<III", raw, 4)
    clear = list(struct.unpack_from("<ffff", raw, 16))
    draw_count, total_verts = struct.unpack_from("<II", raw, 32)
    if ver != 3 or not (1 <= w <= 1920 and 1 <= h <= 1920):
        raise ValueError("bad header")
    if draw_count > MAX_FRAME3_DRAWS or total_verts > MAX_FRAME3_VERTS:
        raise ValueError("too large")
    if not all(math.isfinite(x) for x in clear):
        raise ValueError("bad clear")
    off = 40; draws = []; seen_verts = 0
    vdt = np.dtype([("pos", "<i2", 2), ("col", "u1", 4), ("uv", "<i2", 2)])
    for _ in range(draw_count):
        if off + 72 > len(raw):
            raise ValueError("truncated draw")
        vc, blend = struct.unpack_from("<II", raw, off)
        sc = struct.unpack_from("<iiii", raw, off + 8)
        wrap = struct.unpack_from("<II", raw, off + 24)
        tid = raw[off + 32:off + 72].split(b"\0")[0].decode("ascii", "strict").strip().lower()
        off += 72
        if blend > 2 or vc > MAX_FRAME3_VERTS:
            raise ValueError("bad draw")
        if tid and not TEXTURE_ID_RE.match(tid):
            raise ValueError("bad texture id")
        if off + vc * 12 > len(raw):
            raise ValueError("truncated verts")
        arr = np.frombuffer(raw, dtype=vdt, count=vc, offset=off)
        off += vc * 12; seen_verts += vc
        verts = np.empty((vc, 8), np.float32)
        verts[:, :2] = arr["pos"].astype(np.float32) / 32767.0
        verts[:, 2:6] = arr["col"].astype(np.float32) / 255.0
        verts[:, 6:8] = arr["uv"].astype(np.float32) / 8192.0
        scissor = None
        if sc[2] > 0 and sc[3] > 0:
            sx = max(0, sc[0]); sy = max(0, sc[1])
            sw = min(w, sc[0] + sc[2]) - sx; sh = min(h, sc[1] + sc[3]) - sy
            scissor = (sx, sy, max(0, sw), max(0, sh))
        draws.append({"verts": verts, "blend": blend, "scissor": scissor,
                      "wrap": wrap, "texture_id": tid or None, "texture": None})
    if seen_verts != total_verts or off != len(raw):
        raise ValueError("length mismatch")
    return w, h, clear, draws


def make_renderer():
    try:
        r = GpuRenderer(); r.render(64, 64, [0, 0, 0], []); return r
    except Exception as e:
        print("GPU not reached, CPU fallback:", e, flush=True)
        return CpuRenderer()


class Service:
    def __init__(self, code):
        self.code = code; self.renderer = None; self.lock = threading.RLock()
        self.frames = 0
        self.textures = OrderedDict()  # id -> (width, height, rgba bytes), LRU
        self.texture_bytes = 0
    def ensure(self):
        if self.renderer is None:
            with self.lock:
                if self.renderer is None: self.renderer = make_renderer()
        return self.renderer
    def put_texture(self, tid, w, h, data):
        """Returns (cached, conflict). Same id + same size: cached, the
        stored pixels stay. Same id + different size: conflict, because
        one hash must mean one texture. Evicts LRU past the caps; an
        evicted texture later answers 409 on /draw2 so the phone
        re-uploads instead of getting a wrong frame."""
        with self.lock:
            old = self.textures.get(tid)
            if old is not None:
                if old[0] != w or old[1] != h:
                    return False, True
                self.textures.move_to_end(tid)
                return True, False
            self.textures[tid] = (w, h, data)
            self.texture_bytes += len(data)
            while (len(self.textures) > MAX_CACHE_TEXTURES
                   or self.texture_bytes > MAX_CACHE_BYTES) and len(self.textures) > 1:
                _, (_, _, evicted) = self.textures.popitem(last=False)
                self.texture_bytes -= len(evicted)
            return False, False
    def get_texture(self, tid):
        with self.lock:
            entry = self.textures.get(tid)
            if entry is None:
                return None
            self.textures.move_to_end(tid)
            return (tid, entry[0], entry[1], entry[2])


def handler_factory(svc):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        # Single threaded server (GL context thread) plus driver
        # keep alive: an idle held connection must release the
        # server for health checks. Driver retries on fresh socket.
        timeout = 10
        def log_message(self, *a): pass
        def _json(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Protocol-Version", str(PROTOCOL_VERSION))
            self.end_headers(); self.wfile.write(body)
        def _pair_ok(self):
            if secrets.compare_digest(self.headers.get("X-Pair-Code", ""), svc.code):
                return True
            time.sleep(0.25)
            self.close_connection = True  # body unread, do not reuse socket
            self._json(403, {"error": "pair code galat hai"})
            return False
        def _body(self, limit):
            """Request body bytes, or None after answering 400/413."""
            try:
                n = int(self.headers.get("Content-Length", 0))
            except ValueError:
                n = -1
            if n < 0:
                self.close_connection = True
                self._json(400, {"error": "bad content length"})
                return None
            if n > limit:
                self.close_connection = True
                self._json(413, {"error": "body too large", "limit": limit})
                return None
            return self.rfile.read(n) if n else b""
        def do_GET(self):
            if self.path == "/health":
                r = svc.ensure()
                with svc.lock:
                    count, nbytes = len(svc.textures), svc.texture_bytes
                self._json(200, {"app": "cardswitch-remote", "gpu": r.name,
                                 "gpu_real": r.gpu_real, "pair_required": True,
                                 "protocol_version": PROTOCOL_VERSION,
                                 "texture_cache": count,
                                 "texture_cache_bytes": nbytes,
                                 "texture_cache_max_bytes": MAX_CACHE_BYTES})
            else:
                self._json(404, {"error": "not found"})
        def do_POST(self):
            if self.path == "/draw":
                return self._draw()
            if self.path == "/texture":
                return self._texture()
            if self.path == "/draw2":
                return self._draw2()
            if self.path == "/frame3":
                return self._frame3()
            self.close_connection = True
            self._json(404, {"error": "not found"})
        def _draw(self):
            if not self._pair_ok():
                return
            raw_body = self._body(MAX_BODY)
            if raw_body is None:
                return
            if not raw_body:
                return self._json(400, {"error": "bad body size"})
            try:
                req = json.loads(raw_body)
                w = int(req["w"]); h = int(req["h"])
                assert 64 <= w <= 1920 and 64 <= h <= 1920
                clear = [float(x) for x in req["clear"][:3]]
                verts = [float(x) for x in req["verts"]]
                assert len(verts) % 15 == 0 and len(verts) // 15 <= MAX_TRIS
            except Exception:
                return self._json(400, {"error": "bad draw request"})
            r = svc.ensure()
            t0 = time.perf_counter()
            with svc.lock:
                raw = r.render(w, h, clear, verts)
            from PIL import Image
            img = Image.frombytes("RGB", (w, h), raw).transpose(Image.FLIP_TOP_BOTTOM)
            buf = io.BytesIO(); img.save(buf, "JPEG", quality=80)
            body = buf.getvalue(); svc.frames += 1
            render_ms = (time.perf_counter() - t0) * 1000
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Render-Ms", "%.2f" % render_ms)
            self.send_header("X-Gpu", r.name.encode("ascii", "replace").decode()[:80])
            self.send_header("X-Gpu-Real", "true" if r.gpu_real else "false")
            self.send_header("X-Tris", str(len(verts) // 15))
            self.end_headers(); self.wfile.write(body)
        def _texture(self):
            if not self._pair_ok():
                return
            tid = self.headers.get("X-Texture-Id", "").strip().lower()
            try:
                tw = int(self.headers.get("X-Width", ""))
                th = int(self.headers.get("X-Height", ""))
            except ValueError:
                tw = th = 0
            if not TEXTURE_ID_RE.match(tid):
                self.close_connection = True
                return self._json(400, {"error": "X-Texture-Id must be a hex hash"})
            if not (1 <= tw <= MAX_TEXTURE_DIM and 1 <= th <= MAX_TEXTURE_DIM):
                self.close_connection = True
                return self._json(400, {"error": "bad X-Width/X-Height",
                                        "max_dim": MAX_TEXTURE_DIM})
            if tw * th * 4 > MAX_TEXTURE_BYTES:
                self.close_connection = True
                return self._json(413, {"error": "texture too large",
                                        "limit": MAX_TEXTURE_BYTES})
            data = self._body(MAX_TEXTURE_BYTES)
            if data is None:
                return
            if not data:
                # Empty body = cache probe: lets the driver skip sending
                # pixels it believes the PC already holds.
                entry = svc.get_texture(tid)
                if entry is None:
                    return self._json(409, {"error": "texture not cached",
                                            "code": "texture_missing",
                                            "texture_id": tid})
                if entry[1] != tw or entry[2] != th:
                    return self._json(409, {"error": "texture id size conflict",
                                            "code": "texture_conflict",
                                            "texture_id": tid})
                return self._json(200, {"ok": True, "texture_id": tid,
                                        "cached": True, "width": tw, "height": th,
                                        "bytes": len(entry[3]),
                                        "texture_cache": len(svc.textures)})
            if len(data) != tw * th * 4:
                return self._json(400, {"error": "body must be width*height*4 RGBA bytes",
                                        "expected": tw * th * 4, "got": len(data)})
            cached, conflict = svc.put_texture(tid, tw, th, data)
            if conflict:
                return self._json(409, {"error": "texture id size conflict",
                                        "code": "texture_conflict",
                                        "texture_id": tid})
            self._json(200, {"ok": True, "texture_id": tid, "cached": cached,
                             "width": tw, "height": th, "bytes": len(data),
                             "texture_cache": len(svc.textures)})
        def _draw2(self):
            if not self._pair_ok():
                return
            raw_body = self._body(MAX_DRAW2_BODY)
            if raw_body is None:
                return
            try:
                req = json.loads(raw_body)
                w = int(req["w"]); h = int(req["h"])
                assert 1 <= w <= 1920 and 1 <= h <= 1920
                clear = [float(x) for x in req["clear"][:3]]
                assert len(clear) == 3
                verts = [float(x) for x in req["verts"]]
                assert len(verts) % 21 == 0 and len(verts) // 21 <= MAX_TRIS
                assert all(math.isfinite(x) for x in clear + verts)
                tid = req.get("texture_id")
                if tid is not None:
                    tid = str(tid).strip().lower()
                    assert TEXTURE_ID_RE.match(tid)
            except Exception:
                return self._json(400, {"error": "bad draw2 request"})
            r = svc.ensure()
            t0 = time.perf_counter()
            with svc.lock:
                texture = svc.get_texture(tid) if tid else None
                if tid and texture is None:
                    return self._json(409, {"error": "texture not cached, upload it first",
                                            "code": "texture_missing",
                                            "texture_id": tid})
                body = r.render2(w, h, clear, verts, texture)
            svc.frames += 1
            render_ms = (time.perf_counter() - t0) * 1000
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Render-Ms", "%.2f" % render_ms)
            self.send_header("X-Gpu", r.name.encode("ascii", "replace").decode()[:80])
            self.send_header("X-Gpu-Real", "true" if r.gpu_real else "false")
            self.send_header("X-Texture-Cached", "true" if tid else "false")
            self.send_header("X-Protocol-Version", str(PROTOCOL_VERSION))
            self.send_header("X-Tris", str(len(verts) // 21))
            self.send_header("X-Width", str(w))
            self.send_header("X-Height", str(h))
            self.end_headers(); self.wfile.write(body)
        def _frame3(self):
            if not self._pair_ok():
                return
            raw_body = self._body(MAX_FRAME3_BODY)
            if raw_body is None:
                return
            try:
                w, h, clear, draws = parse_frame3(raw_body)
            except Exception as e:
                return self._json(400, {"error": "bad frame3 request: %s" % e})
            r = svc.ensure()
            t0 = time.perf_counter()
            with svc.lock:
                for d in draws:
                    if d["texture_id"]:
                        d["texture"] = svc.get_texture(d["texture_id"])
                        if d["texture"] is None:
                            return self._json(409, {
                                "error": "texture not cached, upload it first",
                                "code": "texture_missing",
                                "texture_id": d["texture_id"]})
                raw = r.render_frame(w, h, clear, draws)
            svc.frames += 1
            render_ms = (time.perf_counter() - t0) * 1000
            body = raw; encoding = "identity"
            if "zlib" in self.headers.get("X-Accept-Encoding", ""):
                body = zlib.compress(raw, 2); encoding = "zlib"
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Render-Ms", "%.2f" % render_ms)
            self.send_header("X-Gpu", r.name.encode("ascii", "replace").decode()[:80])
            self.send_header("X-Gpu-Real", "true" if r.gpu_real else "false")
            self.send_header("X-Protocol-Version", str(PROTOCOL_VERSION))
            self.send_header("X-Draws", str(len(draws)))
            self.send_header("X-Encoding", encoding)
            self.send_header("X-Raw-Bytes", str(len(raw)))
            self.send_header("X-Width", str(w))
            self.send_header("X-Height", str(h))
            self.end_headers(); self.wfile.write(body)
    return H


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--code", default="123456")
    a = ap.parse_args()
    svc = Service(a.code)
    print("CardSwitch Remote server on port", a.port,
          "protocol", PROTOCOL_VERSION, flush=True)
    # Single threaded on purpose: the moderngl/OpenGL context is bound to
    # the thread that created it. A threaded server creates the context
    # in one request thread and renders in another, which fails on
    # Windows with "cannot create buffer" and drops the connection.
    HTTPServer(("0.0.0.0", a.port), handler_factory(svc)).serve_forever()
