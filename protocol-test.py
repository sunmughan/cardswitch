#!/usr/bin/env python3
"""Wireless GPU protocol v1 test. Sirf Python standard library.

Chalao:
  python protocol-test.py http://127.0.0.1:8765 123456
  python protocol-test.py http://192.168.1.10:8765 123456

Code PC app par dikhne wala 6 digit pair code hai.
Har jaanch PASS ya FAIL bolti hai. Aakhir me kul number aata hai.
Exit code 0 matlab sab pass, 1 matlab kuch fail, 2 matlab galat istemal.
"""

import json
import sys
import time
import urllib.error
import urllib.request

RESULTS = []


def report(ok, name, detail=""):
    RESULTS.append(ok)
    print(("PASS" if ok else "FAIL"), name, ("| " + detail) if detail else "")


def fetch(base, path, code=None, timeout=10):
    req = urllib.request.Request(base + path, method="GET")
    if code is not None:
        req.add_header("X-Pair-Code", code)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, dict(resp.headers), body, (time.perf_counter() - started) * 1000
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, dict(exc.headers), body, (time.perf_counter() - started) * 1000


def header(headers, name):
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def main(argv):
    if len(argv) != 3:
        print("Istemaal: python protocol-test.py <base_url> <6_digit_code>")
        print("Example:  python protocol-test.py http://127.0.0.1:8765 123456")
        return 2
    base = argv[1].rstrip("/")
    code = argv[2].strip()
    if not (code.isdigit() and len(code) == 6):
        print("FAIL code | 6 digit ka code do, aage wala zero bhi rakho")
        return 2
    wrong = "000000" if code != "000000" else "111111"
    print("Server:", base)

    # 1. Health bina code ke
    try:
        status, headers, body, ms = fetch(base, "/health")
    except Exception as exc:
        report(False, "health pahuncha", str(exc))
        print("Kul: 0/1 pass. Server chal raha hai ya nahi, pehle ye dekho.")
        return 1
    report(status == 200, "health status 200", "mila %s, %.0f ms" % (status, ms))
    try:
        health = json.loads(body.decode("utf-8", "replace"))
    except Exception:
        health = {}
        report(False, "health JSON", body[:120].decode("utf-8", "replace"))
    if health:
        report(health.get("app") == "wireless-gpu", "health app naam",
               "mila %r" % health.get("app"))
        report(health.get("version") == 1, "health version 1",
               "mila %r" % health.get("version"))
        report(isinstance(health.get("gpu"), str) and bool(health.get("gpu")),
               "health gpu naam", "mila %r" % health.get("gpu"))
        report(isinstance(health.get("gpu_real"), bool), "health gpu_real bool",
               "mila %r" % health.get("gpu_real"))
        report(health.get("pair_required") is True, "health pair_required true",
               "mila %r" % health.get("pair_required"))

    frame_path = "/frame?yaw=0.7&pitch=0.45&zoom=1.0&w=480&t=1.0"

    # 2. Galat code par 403
    try:
        status, headers, body, ms = fetch(base, frame_path, code=wrong)
        report(status == 403, "galat code par 403",
               "mila %s, %.0f ms, body %s" % (status, ms, body[:100].decode("utf-8", "replace")))
    except Exception as exc:
        report(False, "galat code par 403", str(exc))

    # 3. Bina code ke frame nahi
    try:
        status, headers, body, ms = fetch(base, frame_path)
        report(status == 403, "bina code frame band", "mila %s" % status)
    except Exception as exc:
        report(False, "bina code frame band", str(exc))

    # 4. Sahi code par JPEG frame aur teeno header
    try:
        status, headers, body, ms = fetch(base, frame_path, code=code, timeout=30)
        report(status == 200, "sahi code frame 200",
               "mila %s, %.0f ms, %d bytes" % (status, ms, len(body)))
        ctype = (header(headers, "Content-Type") or "").lower()
        report("image/jpeg" in ctype, "frame type jpeg", "mila %r" % ctype)
        report(body[:2] == b"\xff\xd8" and body[-2:] == b"\xff\xd9",
               "frame JPEG nishan", "shuru %s aakhir %s" % (body[:2].hex(), body[-2:].hex()))
        render_ms = header(headers, "X-Render-Ms")
        report(render_ms is not None and render_ms.replace(".", "", 1).isdigit(),
               "header X-Render-Ms", "mila %r" % render_ms)
        gpu = header(headers, "X-Gpu")
        report(bool(gpu), "header X-Gpu", "mila %r" % gpu)
        frame_bytes = header(headers, "X-Frame-Bytes")
        report(frame_bytes is not None and frame_bytes.isdigit()
               and int(frame_bytes) == len(body),
               "header X-Frame-Bytes body barabar",
               "header %r, body %d" % (frame_bytes, len(body)))
    except Exception as exc:
        report(False, "sahi code frame 200", str(exc))

    # 5. Stats sahi code ke saath, aur galat code par band
    try:
        status, headers, body, ms = fetch(base, "/stats", code=code)
        report(status == 200, "stats status 200", "mila %s, %.0f ms" % (status, ms))
        try:
            stats = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            stats = {}
            report(False, "stats JSON", body[:120].decode("utf-8", "replace"))
        if stats:
            for field in ("fps", "frames", "render_ms_avg", "clients"):
                report(isinstance(stats.get(field), (int, float)),
                       "stats " + field + " number", "mila %r" % stats.get(field))
            report(isinstance(stats.get("gpu"), str) and bool(stats.get("gpu")),
                   "stats gpu naam", "mila %r" % stats.get("gpu"))
            report(isinstance(stats.get("gpu_real"), bool), "stats gpu_real bool",
                   "mila %r" % stats.get("gpu_real"))
            if isinstance(stats.get("frames"), (int, float)):
                report(stats["frames"] >= 1, "stats frames gintee badhi",
                       "mila %r" % stats["frames"])
    except Exception as exc:
        report(False, "stats status 200", str(exc))
    try:
        status, headers, body, ms = fetch(base, "/stats", code=wrong)
        report(status == 403, "stats galat code par 403", "mila %s" % status)
    except Exception as exc:
        report(False, "stats galat code par 403", str(exc))

    passed = sum(1 for ok in RESULTS if ok)
    print("Kul: %d/%d pass" % (passed, len(RESULTS)))
    print("Natija:", "PASS" if passed == len(RESULTS) else "FAIL")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
