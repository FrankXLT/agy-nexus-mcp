"""Standalone pure-Python CDP headless visual matrix runner (zero Playwright/Selenium)."""
from __future__ import annotations

import base64, contextlib, hashlib, http.client, json, os, re, shlex, shutil, signal, socket, struct, subprocess, sys, tempfile, time, urllib.error, urllib.request, zlib
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlsplit, urlunsplit

from .visual_matrix_auth import DeadboltAuthError, authenticate_deadbolt_session, inject_deadbolt_cookies
from .visual_matrix_checks import run_behavioral_dom_checks, wait_for_studio_hydration

VIEWPORT_PRESETS: dict[str, tuple[int, int]] = {
    "390": (390, 844), "390px": (390, 844), "mobile": (390, 844),
    "860": (860, 1080), "860px": (860, 1080), "foldable": (860, 1080),
    "1440": (1440, 900), "1440px": (1440, 900), "desktop": (1440, 900),
}
DEFAULT_PRESET, DEFAULT_THEMES = "390,860,1440", ("light", "dark")
READY_CODES, CACHE_FILENAME, MAX_SUMMARY_BYTES = (200, 204, 301, 302, 401), ".visual_matrix_cache.json", 2048

class BrowserNotFoundError(RuntimeError): """Raised when no supported Chrome/Chromium/Edge binary is found."""
class CDPError(RuntimeError): """Raised on Chrome DevTools Protocol transport or command errors."""
class ServerError(RuntimeError): """Raised when a managed preview server fails to start or become healthy."""

def discover_browser_binary(browser_path: str | None = None) -> str:
    """Discover Chrome, Chromium, or Edge binary across Linux, macOS, and Windows."""
    plat = sys.platform
    if browser_path:
        if Path(browser_path).expanduser().is_file(): return str(Path(browser_path).expanduser())
        raise BrowserNotFoundError(f"Explicit --browser-path missing on {plat}: {browser_path!r}")
    for k in ("CHROME_BINARY", "BROWSER_BINARY"):
        if (v := os.environ.get(k, "").strip()) and Path(v).expanduser().is_file(): return str(Path(v).expanduser())
    if plat == "darwin":
        names = ("google-chrome", "chromium", "microsoft-edge")
        paths = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    elif plat.startswith("win"):
        names = ("chrome", "chrome.exe", "msedge", "msedge.exe", "chromium.exe")
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        paths = [os.path.join(r, rel) for r in roots if r for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe", r"Chromium\Application\chrome.exe")]
    else:
        names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable")
        paths = ["/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium", "/opt/google/chrome/chrome", "/usr/bin/microsoft-edge", "/opt/microsoft/msedge/msedge"]
    for cand in [*(shutil.which(n) for n in names), *paths]:
        if cand and Path(cand).is_file(): return cand
    raise BrowserNotFoundError(f"No Chrome/Chromium/Edge binary found for platform={plat}. Pass --browser-path or set CHROME_BINARY.")


def _terminate_proc(proc: subprocess.Popen[bytes] | None) -> None:
    """Terminate a process group cleanly across POSIX and Windows."""
    if proc is None: return
    if sys.platform.startswith("win"):
        try: subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired): proc.kill()
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try: os.killpg(proc.pid, sig); proc.wait(timeout=3.0); return
        except (ProcessLookupError, PermissionError): return
        except subprocess.TimeoutExpired: continue


class CDPClient:
    """Pure-Python RFC 6455 WebSocket + Chrome DevTools Protocol client."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        u = urlparse(ws_url)
        if u.scheme != "ws" or not u.hostname or not u.port: raise CDPError(f"Unsupported CDP WebSocket URL: {ws_url!r}")
        self._rx_buf, self._msg_chunks = bytearray(), []
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        try:
            sock.settimeout(timeout)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            sock.sendall(f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode("ascii"))
            buf = b""
            while b"\r\n\r\n" not in buf and (chunk := sock.recv(4096)): buf += chunk
            if b"\r\n\r\n" not in buf: raise CDPError("WebSocket handshake failed: EOF")
            hdr_bytes, rest = buf.split(b"\r\n\r\n", 1)
            hdr = hdr_bytes.decode("latin1", errors="replace")
            first_line = hdr.splitlines()[0] if hdr.splitlines() else ""
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode("ascii")
            if not first_line or " 101 " not in first_line or accept.lower() not in hdr.lower():
                raise CDPError(f"WebSocket handshake failed: {first_line or 'EOF'}")
            self._rx_buf.extend(rest)
        except BaseException:
            with contextlib.suppress(OSError): sock.close()
            raise
        self._sock, self._seq, self.events = sock, 0, []

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask, n = os.urandom(4), len(payload)
        hdr = bytearray([0x80 | (opcode & 0x0F)])
        hdr.extend([0x80 | n] if n < 126 else ([0x80 | 126, *struct.pack("!H", n)] if n < 65536 else [0x80 | 127, *struct.pack("!Q", n)]))
        self._sock.sendall(bytes(hdr) + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(payload)))

    def _try_pop_frame(self) -> tuple[bool, int, bytes] | None:
        if len(self._rx_buf) < 2: return None
        b1, b2 = self._rx_buf[0], self._rx_buf[1]
        fin, op, n, pos = (b1 & 0x80) != 0, b1 & 0x0F, b2 & 0x7F, 2
        if n == 126:
            if len(self._rx_buf) < 4: return None
            n, pos = struct.unpack("!H", self._rx_buf[2:4])[0], 4
        elif n == 127:
            if len(self._rx_buf) < 10: return None
            n, pos = struct.unpack("!Q", self._rx_buf[2:10])[0], 10
        masked = (b2 & 0x80) != 0
        total = pos + (4 if masked else 0) + n
        if len(self._rx_buf) < total: return None
        payload = bytes(self._rx_buf[pos + (4 if masked else 0):total])
        if masked:
            mask = bytes(self._rx_buf[pos:pos + 4])
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        del self._rx_buf[:total]
        return fin, op, payload

    def _recv_msg(self, timeout: float) -> dict[str, Any]:
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            if (frame := self._try_pop_frame()) is None:
                if (rem := deadline - time.monotonic()) <= 0: raise TimeoutError("CDP WebSocket read timed out")
                self._sock.settimeout(rem)
                if not (chunk := self._sock.recv(65536)): raise CDPError("CDP WebSocket closed unexpectedly")
                self._rx_buf.extend(chunk); continue
            fin, op, data = frame
            if op == 0x8: raise CDPError("CDP WebSocket closed by browser")
            if op == 0x9: self._send_frame(0xA, data); continue
            if op != 0xA:
                self._msg_chunks.append(data)
                if fin:
                    raw = b"".join(self._msg_chunks); self._msg_chunks.clear()
                    return json.loads(raw.decode("utf-8", errors="replace"))

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
        """Send a CDP command and wait for its matching response."""
        self._seq += 1
        req_id, deadline = self._seq, time.monotonic() + timeout
        self._send_frame(0x1, json.dumps({"id": req_id, "method": method, "params": params or {}}).encode("utf-8"))
        while (rem := deadline - time.monotonic()) > 0:
            try: msg = self._recv_msg(rem)
            except (TimeoutError, socket.timeout) as exc: raise CDPError(f"CDP timeout waiting for {method}") from exc
            if msg.get("id") == req_id:
                if "error" in msg: raise CDPError(f"{method}: {msg['error'].get('message', msg['error'])}")
                return msg.get("result") or {}
            if "method" in msg: self.events.append(msg)
        raise CDPError(f"CDP timeout waiting for {method}")

    def wait_event(self, event_name: str, timeout: float = 10.0) -> bool:
        """Wait until an event with method==event_name arrives or timeout expires."""
        deadline = time.monotonic() + timeout
        while not any(ev.get("method") == event_name for ev in self.events) and time.monotonic() < deadline:
            with contextlib.suppress(TimeoutError, socket.timeout):
                msg = self._recv_msg(min(max(0.05, deadline - time.monotonic()), 0.5))
                if "method" in msg: self.events.append(msg)
        return any(ev.get("method") == event_name for ev in self.events)

    def eval_js(self, expr: str, timeout: float = 15.0) -> Any:
        """Evaluate JavaScript in page context via Runtime.evaluate."""
        res = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True}, timeout=timeout)
        if "exceptionDetails" in res: raise CDPError(str(res["exceptionDetails"].get("text") or "JS exception"))
        return (res.get("result") or {}).get("value")

    def drain_errors(self, ignore_re: re.Pattern[str] | None = None) -> list[dict[str, Any]]:
        """Drain buffered console errors, JS exceptions, and browser log errors."""
        out, (evs, self.events) = [], (self.events, [])
        for ev in evs:
            m, p, text, check = ev.get("method"), ev.get("params") or {}, "", ""
            if m == "Runtime.exceptionThrown":
                det = p.get("exceptionDetails") or {}
                text, check = (det.get("exception") or {}).get("description") or det.get("text") or "JS exception", "js_exception"
            elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                text, check = " ".join(str(a.get("value") or a.get("description") or "") for a in p.get("args") or []).strip() or "console.error", "console_error"
            elif m == "Log.entryAdded" and (ent := p.get("entry") or {}).get("level") == "error":
                url_s = str(ent.get("url") or "")
                if url_s.endswith("/favicon.ico"): continue
                text, check = f"{ent.get('text') or 'browser log error'} {url_s}".strip(), "console_error"
            if check and not (ignore_re and ignore_re.search(text)): out.append({"check": check, "measured": text[:140]})
        return out

    def close(self) -> None:
        """Send WebSocket close frame best-effort and close socket."""
        for fn in (lambda: self._send_frame(0x8, b""), self._sock.close):
            with contextlib.suppress(OSError): fn()


class HeadlessBrowser:
    """Isolated headless Chrome/Edge session with strict GPU isolation and cleanup."""

    def __init__(self, binary: str, timeout: float = 15.0) -> None:
        self.binary, self.timeout, self.proc, self.tmp_dir, self.cdp = binary, timeout, None, None, None

    def __enter__(self) -> CDPClient:
        self.tmp_dir = tempfile.TemporaryDirectory(prefix="agy_vmat_")
        flags = [self.binary, "--headless=new", "--disable-gpu", "--disable-vulkan", "--use-gl=angle", "--use-angle=swiftshader-webgl", "--no-first-run", "--no-default-browser-check", "--remote-debugging-port=0", f"--user-data-dir={self.tmp_dir.name}", *(["--ozone-platform=headless"] if sys.platform.startswith("linux") else []), "about:blank"]
        self.proc = subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({} if sys.platform.startswith("win") else {"start_new_session": True}))
        try:
            deadline, port, pf = time.monotonic() + self.timeout, "", Path(self.tmp_dir.name) / "DevToolsActivePort"
            while time.monotonic() < deadline and not port:
                if self.proc.poll() is not None: raise CDPError(f"Browser exited early (code {self.proc.returncode})")
                if pf.is_file() and len(lines := pf.read_text(encoding="utf-8", errors="ignore").splitlines()) >= 2 and lines[0].isdigit(): port = lines[0]
                else: time.sleep(0.05)
            if not port: raise CDPError(f"Timed out waiting for DevToolsActivePort within {self.timeout}s")
            while True:
                try: urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3.0).read(); break
                except (ConnectionRefusedError, urllib.error.URLError) as exc:
                    if self.proc.poll() is not None: raise CDPError(f"Browser exited early (code {self.proc.returncode})") from exc
                    if time.monotonic() >= deadline: raise CDPError(f"Timed out waiting for /json/version: {exc}") from exc
                    time.sleep(0.05)
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3.0).read())
            ws_url = next((t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), "")
            if not ws_url: ws_url = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT"), timeout=3.0).read())["webSocketDebuggerUrl"]
            self.cdp = CDPClient(str(ws_url), timeout=self.timeout)
            for domain in ("Page", "Runtime", "DOM", "Log"): self.cdp.call(f"{domain}.enable")
            return self.cdp
        except BaseException:
            self.__exit__(None, None, None); raise

    def __exit__(self, *_exc: Any) -> None:
        if self.cdp is not None: self.cdp.close(); self.cdp = None
        proc, self.proc = self.proc, None; _terminate_proc(proc)
        if self.tmp_dir is not None:
            with contextlib.suppress(OSError): self.tmp_dir.cleanup()
            self.tmp_dir = None


class ManagedServer:
    """Start a preview server in its own process group with POSIX/Windows teardown."""

    def __init__(self, cmd: str, health_url: str, timeout: float = 20.0, cwd: str | None = None) -> None:
        self.cmd, self.health_url, self.timeout, self.cwd, self.proc = cmd, health_url, timeout, cwd, None

    def _probe(self) -> bool:
        if not self.health_url: return True
        try:
            with urllib.request.urlopen(self.health_url, timeout=1.5) as r: return r.status in READY_CODES
        except urllib.error.HTTPError as exc: return exc.code in READY_CODES
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError): return False

    def __enter__(self) -> "ManagedServer":
        if not self.cmd.strip(): raise ServerError("empty --server-cmd")
        kw: dict[str, Any] = {"cwd": self.cwd or None, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        kw["creationflags" if sys.platform.startswith("win") else "start_new_session"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform.startswith("win") else True
        try:
            self.proc = subprocess.Popen(shlex.split(self.cmd, posix=not sys.platform.startswith("win")), **kw)
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                if self.proc.poll() is not None: raise ServerError(f"server exited early (code {self.proc.returncode})")
                if self._probe(): return self
                time.sleep(0.1)
            raise ServerError(f"server not healthy within {self.timeout}s at {self.health_url}")
        except BaseException as exc:
            self.__exit__(None, None, None)
            if isinstance(exc, (OSError, ValueError)): raise ServerError(f"cannot start server: {exc}") from exc
            raise

    def __exit__(self, *_exc: Any) -> None:
        proc, self.proc = self.proc, None; _terminate_proc(proc)


def _decode_png_rgba(data: bytes) -> tuple[int, int, bytearray]:
    """Decode 8-bit non-interlaced RGB/RGBA PNG bytes to RGBA bytearray."""
    if data[:8] != b"\x89PNG\r\n\x1a\n": raise ValueError("Invalid PNG signature")
    pos, w, h, ctype, idat = 8, 0, 0, 0, bytearray()
    while pos + 8 <= len(data):
        ln, tag = struct.unpack("!I4s", data[pos:pos + 8]); chunk, pos = data[pos + 8:pos + 8 + ln], pos + 12 + ln
        if tag == b"IHDR":
            w, h, d, ctype, comp, filt, inter = struct.unpack("!IIBBBBB", chunk)
            if d != 8 or comp or filt or inter or ctype not in (2, 6): raise ValueError(f"Unsupported PNG (depth={d}, ctype={ctype}, inter={inter})")
        elif tag == b"IDAT": idat.extend(chunk)
        elif tag == b"IEND": break
    bpp, raw = (4 if ctype == 6 else 3), zlib.decompress(bytes(idat))
    stride, out, prev = w * bpp, bytearray(w * h * 4), bytearray(w * bpp)
    for y in range(h):
        off = y * (stride + 1); ft, cur = raw[off], bytearray(raw[off + 1:off + 1 + stride])
        for i in range(stride):
            a, b, c = (cur[i - bpp] if i >= bpp else 0), prev[i], (prev[i - bpp] if i >= bpp else 0)
            if ft == 1: cur[i] = (cur[i] + a) & 0xFF
            elif ft == 2: cur[i] = (cur[i] + b) & 0xFF
            elif ft == 3: cur[i] = (cur[i] + ((a + b) >> 1)) & 0xFF
            elif ft == 4: p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c); cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 0xFF
        prev, dst = cur, y * w * 4
        if bpp == 4: out[dst:dst + w * 4] = cur
        else:
            for x in range(w): out[dst + x * 4:dst + x * 4 + 4] = bytes((cur[x * 3], cur[x * 3 + 1], cur[x * 3 + 2], 255))
    return w, h, out


def compose_paired_plate(light_path: Path, dark_path: Path, out_path: Path | None = None) -> Path:
    """Combine light (left) and dark (right) PNGs side-by-side into <stem>__paired.png."""
    out_path = out_path or light_path.with_name(f"{re.sub(r'_(light)(?=_|$)', '', light_path.stem)}__paired.png")
    try:
        from PIL import Image
        with Image.open(light_path) as im_l, Image.open(dark_path) as im_d:
            rl, rd = im_l.convert("RGBA"), im_d.convert("RGBA")
            canvas = Image.new("RGBA", (rl.width + rd.width, max(rl.height, rd.height)), (0, 0, 0, 255))
            canvas.paste(rl, (0, 0)); canvas.paste(rd, (rl.width, 0)); canvas.save(out_path, format="PNG")
    except ImportError:
        ck = lambda tag, p: struct.pack("!I", len(p)) + tag + p + struct.pack("!I", zlib.crc32(tag + p) & 0xFFFFFFFF)
        w1, h1, p1 = _decode_png_rgba(light_path.read_bytes()); w2, h2, p2 = _decode_png_rgba(dark_path.read_bytes())
        tw, th = w1 + w2, max(h1, h2); cv = bytearray(b"\x00\x00\x00\xff" * (tw * th))
        for y in range(h1): cv[y * tw * 4:y * tw * 4 + w1 * 4] = p1[y * w1 * 4:(y + 1) * w1 * 4]
        for y in range(h2): cv[(y * tw + w1) * 4:(y * tw + w1 + w2) * 4] = p2[y * w2 * 4:(y + 1) * w2 * 4]
        rows = b"".join(b"\x00" + bytes(cv[y * tw * 4:(y + 1) * tw * 4]) for y in range(th))
        out_path.write_bytes(b"\x89PNG\r\n\x1a\n" + ck(b"IHDR", struct.pack("!IIBBBBB", tw, th, 8, 6, 0, 0, 0)) + ck(b"IDAT", zlib.compress(rows, 6)) + ck(b"IEND", b""))
    return out_path


def parse_viewports(raw: str | list[Any]) -> list[tuple[int, int]]:
    """Parse preset names ('390,860,1440') or 'WxH' dimensions into (w, h) tuples."""
    items = [s.strip() for s in raw.split(",")] if isinstance(raw, str) else [str(x).strip() for x in raw]
    out: list[tuple[int, int]] = []
    for item in filter(None, items):
        low = item.lower()
        if low in VIEWPORT_PRESETS: out.append(VIEWPORT_PRESETS[low])
        elif re.fullmatch(r"\d+x\d+", low) and all(int(n) > 0 for n in low.split("x", 1)):
            out.append((int(low.split("x", 1)[0]), int(low.split("x", 1)[1])))
        else: raise ValueError(f"Unknown or invalid viewport: {item!r}")
    if not out: raise ValueError("At least one viewport is required")
    return out


def load_spec(raw: str) -> dict[str, Any]:
    """Load and validate a visual matrix spec from file path or inline JSON."""
    text = raw if raw.lstrip().startswith(("{", "[")) else Path(raw).expanduser().read_text(encoding="utf-8")
    spec = json.loads(text)
    spec = {"entries": spec} if isinstance(spec, list) else spec
    if not isinstance(spec, dict) or not spec.get("entries"): raise ValueError("Matrix spec requires a non-empty 'entries' list")
    for e in spec["entries"]:
        if not isinstance(e, dict) or not (e.get("url") or e.get("path") is not None): raise ValueError(f"Matrix entry needs 'url' or 'path': {e!r}")
    if spec.get("ignore_console_regex"): re.compile(str(spec["ignore_console_regex"]))
    return spec
def compute_watch_sha(cwd: str, watch_paths: list[str], spec: dict[str, Any]) -> str:
    """Compute SHA-256 over watched files/directories and spec configuration."""
    h = hashlib.sha256()
    for wp in sorted(watch_paths):
        p = Path(wp).expanduser()
        p = p if p.is_absolute() else Path(cwd) / p
        h.update(wp.encode("utf-8"))
        if p.is_file(): h.update(p.read_bytes())
        elif p.is_dir():
            for ch in sorted(f for f in p.rglob("*") if f.is_file()): h.update(str(ch.relative_to(p)).encode("utf-8") + ch.read_bytes())
        else: h.update(b"<missing>")
    h.update(json.dumps({**{k: spec.get(k) for k in ("base_url", "extra_headers", "ignore_console_regex", "theme_query_param", "paired", "server")}, "deadbolt_auth": bool(spec.get("deadbolt_auth"))}, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()

def _run_actions(cdp: CDPClient, actions: list[dict[str, Any]], vp_label: str) -> list[dict[str, Any]]:
    """Execute declarative actions: localStorage, click, wait_selector, wait_ms, eval."""
    failures: list[dict[str, Any]] = []
    for act in actions:
        kind = str(act.get("type", "")).strip()
        try:
            if kind == "localStorage": cdp.eval_js(f"localStorage.setItem({json.dumps(str(act['key']))}, {json.dumps(str(act.get('value', '')))});")
            elif kind == "click":
                sel = str(act["selector"])
                if not cdp.eval_js(f"(() => {{ const el = document.querySelector({json.dumps(sel)}); if (!el) return false; el.click(); return true; }})()"):
                    failures.append({"check": "click_missing", "viewport": vp_label, "measured": sel[:80]})
            elif kind == "wait_selector":
                sel, dl = str(act["selector"]), time.monotonic() + float(act.get("timeout_ms", 5000)) / 1000.0
                while not cdp.eval_js(f"Boolean(document.querySelector({json.dumps(sel)}))"):
                    if time.monotonic() >= dl: failures.append({"check": "wait_selector_timeout", "viewport": vp_label, "measured": sel[:80]}); break
                    time.sleep(0.1)
            elif kind == "wait_ms": time.sleep(max(0.0, float(act.get("ms", 0)) / 1000.0))
            elif kind == "eval": cdp.eval_js(str(act["script"]))
            elif kind: failures.append({"check": "unknown_action", "viewport": vp_label, "measured": kind})
        except (KeyError, CDPError, ValueError) as exc: failures.append({"check": f"action_{kind}", "viewport": vp_label, "measured": str(exc)[:100]})
    return failures


def _validate_target_url(url: str) -> str:
    """Validate that target URL uses http, https, or file scheme."""
    raw = str(url or "").strip(); u = urlparse(raw)
    if u.scheme.lower() not in ("http", "https", "file") or (u.scheme.lower() in ("http", "https") and not u.netloc):
        raise ValueError(f"Disallowed or missing target URL scheme: {url!r}")
    return raw


def _atomic_write_bytes(dest: Path, data: bytes, cache_root: Path | None = None) -> None:
    """Enforce 0o700 on cache_root and atomically write dest with 0o600 + O_NOFOLLOW."""
    if cache_root is not None:
        cache_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not cache_root.is_symlink(): os.chmod(cache_root, 0o700)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as f: f.write(data)
        os.chmod(tmp, 0o600); os.replace(tmp, dest)
    except BaseException:
        with contextlib.suppress(OSError): tmp.unlink()
        raise


def _render_case(cdp: CDPClient, case: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Navigate, apply theme/storage/actions, run geometry/error gates, and capture PNG."""
    entry, theme, (w, h) = case["entry"], case["theme"], case["vp"]
    vp_label, target_url = f"{w}x{h}", _validate_target_url(case["url"])
    if bool(entry.get("theme_query_param", spec.get("theme_query_param", True))) and theme in ("light", "dark"):
        parts = urlsplit(target_url)
        qs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "theme"] + [("theme", theme)]
        target_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(qs), parts.fragment))
    cdp.events.clear()
    cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": w < 768})
    cdp.call("Emulation.setEmulatedMedia", {"media": "screen", "features": [{"name": "prefers-color-scheme", "value": theme}] if theme in ("light", "dark") else []})
    nav = cdp.call("Page.navigate", {"url": target_url})
    if nav.get("errorText"): return {"ok": False, "failures": [{"check": "navigation", "viewport": vp_label, "measured": str(nav["errorText"])[:120]}], "png": None}
    cdp.wait_event("Page.loadEventFired", timeout=10.0)
    ls = {**(spec.get("local_storage") or {}), **(entry.get("local_storage") or {}), **({"theme": theme} if theme in ("light", "dark") else {})}
    if ls or cdp.eval_js("localStorage.length > 0"):
        cdp.eval_js(f"localStorage.clear(); for (const [k,v] of Object.entries({json.dumps(ls)})) localStorage.setItem(k, String(v));")
        cdp.events.clear(); cdp.call("Page.reload", {}); cdp.wait_event("Page.loadEventFired", timeout=10.0)
    if theme in ("light", "dark"): cdp.eval_js(f"document.documentElement.setAttribute('data-theme', {json.dumps(theme)});")
    actions = ([*([{"type": "wait_selector", "selector": entry["wait_selector"]}] if entry.get("wait_selector") else []), *(entry.get("actions") or [])])
    failures = _run_actions(cdp, actions, vp_label)
    failures.extend(wait_for_studio_hydration(cdp, entry, spec, vp_label))
    cdp.call("DOM.getDocument", {"depth": 0})
    audit = cdp.eval_js("(() => ({sw: document.documentElement ? document.documentElement.scrollWidth : 0, iw: window.innerWidth || 0, broken: Array.from(document.images || []).filter(i => !i.complete || i.naturalWidth === 0).map(i => i.getAttribute('src') || i.alt || '<img?>')}))()") or {}
    max_ov = int(entry.get("max_overflow_px", 2))
    if int(audit.get("sw", 0)) > int(audit.get("iw", 0)) + max_ov: failures.append({"check": "horizontal_overflow", "viewport": vp_label, "measured": f"{audit.get('sw')}>{audit.get('iw')}+{max_ov}"})
    failures.extend({"check": "broken_image", "viewport": vp_label, "measured": str(src)[:100]} for src in (audit.get("broken") or [])[:5])
    shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
    failures.extend(run_behavioral_dom_checks(cdp, entry, vp_label))
    rx_raw = entry.get("ignore_console_regex") or spec.get("ignore_console_regex")
    failures.extend(cdp.drain_errors(re.compile(str(rx_raw)) if rx_raw else None))
    return {"ok": not failures, "failures": failures, "png": base64.b64decode(shot["data"])}


def _cap_summary(summary: dict[str, Any], limit: int = MAX_SUMMARY_BYTES) -> dict[str, Any]:
    """Trim list fields cleanly so compact JSON output stays strictly under limit bytes."""
    sz = lambda: len(json.dumps(summary, separators=(",", ":")).encode("utf-8"))
    for key in ("saved_files", "failures"):
        items = summary.get(key)
        while isinstance(items, list) and items and sz() >= limit:
            items.pop()
            if key == "saved_files" and items: items[-1] = "+more"
    if sz() >= limit and "out_dir" in summary: summary["out_dir"] = ""
    return summary


def run_visual_matrix(
    spec_raw: str, *, preset: str = DEFAULT_PRESET, themes: str | None = None, out_dir: str | None = None,
    prefix: str = "vmat", cache_dir: str | None = None, no_cache: bool = False, paired: bool | None = None,
    browser_path: str | None = None, server_cmd: str | None = None, health_url: str | None = None,
    server_timeout: float | None = None, server_cwd: str | None = None,
) -> dict[str, Any]:
    """Execute the visual matrix with SHA-256 caching, optional server, and paired plates."""
    spec = load_spec(spec_raw)
    cwd = server_cwd or (spec.get("server") or {}).get("cwd") or os.getcwd()
    out_p = Path(out_dir or tempfile.mkdtemp(prefix="vmat_out_")).expanduser(); out_p.mkdir(parents=True, exist_ok=True)
    cache_root = Path(cache_dir or (Path(cwd) / ".visual_matrix_cache")).expanduser(); cache_file = cache_root / CACHE_FILENAME
    try:
        loaded = {} if (no_cache or cache_file.is_symlink()) else json.loads(cache_file.read_text(encoding="utf-8"))
        cache_db = loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError): cache_db = {}
    state_sha = compute_watch_sha(cwd, list(spec.get("watch_paths") or spec.get("watch_files") or []), spec)
    base, cases, pending, cache_hits = str(spec.get("base_url") or ""), [], [], 0
    for idx, e in enumerate(spec["entries"]):
        url = _validate_target_url(e.get("url") or (urljoin(base.rstrip("/") + "/", str(e.get("path", "")).lstrip("/")) if base else ""))
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(e.get("name") or f"entry{idx}"))
        th_list = [t.strip() for t in themes.split(",") if t.strip()] if themes else (e.get("themes") or spec.get("themes") or DEFAULT_THEMES)
        for th in th_list:
            for w, h in parse_viewports(e.get("viewports") or spec.get("viewports") or preset):
                c = {"idx": idx, "entry": e, "name": name, "url": url, "theme": str(th), "vp": (w, h), "fname": f"{prefix}_{name}_{re.sub(r'[^A-Za-z0-9._-]+', '_', str(th))}_{w}x{h}.png"}
                c["fp"] = hashlib.sha256((state_sha + json.dumps({"e": e, "u": url, "t": str(th), "v": (w, h)}, sort_keys=True, default=str)).encode()).hexdigest()
                cases.append(c)
                rec, c_png = (None if no_cache else cache_db.get(c["fp"])), cache_root / f"{c['fp']}.png"
                if isinstance(rec, dict) and rec.get("status") == "PASS" and not c_png.is_symlink() and c_png.is_file() and hashlib.sha256(c_png.read_bytes()).hexdigest() == rec.get("png_sha256"):
                    shutil.copyfile(c_png, out_p / c["fname"]); c["result"], cache_hits = {"ok": True, "failures": []}, cache_hits + 1
                else: pending.append(c)
    rendered_count, error_msg = 0, ""
    if pending:
        srv = spec.get("server") or {}
        cmd, h_url, s_to = server_cmd or srv.get("cmd", ""), health_url or srv.get("health_url", ""), float(server_timeout or srv.get("timeout", 20.0))
        try:
            binary = discover_browser_binary(browser_path)
            auth_base = base or f"{urlsplit(pending[0]['url']).scheme}://{urlsplit(pending[0]['url']).netloc}"
            with (ManagedServer(cmd, h_url, s_to, cwd) if cmd else contextlib.nullcontext()):
                auth_cookies = authenticate_deadbolt_session(auth_base) if bool(spec.get("deadbolt_auth")) else []
                with HeadlessBrowser(binary) as cdp:
                    if auth_cookies: inject_deadbolt_cookies(cdp, auth_cookies)
                    for c in pending:
                        res = _render_case(cdp, c, spec)
                        c["result"], rendered_count = res, rendered_count + 1
                        if res.get("png") is not None:
                            (out_p / c["fname"]).write_bytes(res["png"])
                            if res["ok"] and not no_cache:
                                _atomic_write_bytes(cache_root / f"{c['fp']}.png", res["png"], cache_root)
                                cache_db[c["fp"]] = {"status": "PASS", "png_sha256": hashlib.sha256(res["png"]).hexdigest()}
        except (BrowserNotFoundError, CDPError, DeadboltAuthError, ServerError, OSError, ValueError) as exc: error_msg = str(exc).splitlines()[0][:180]
    if rendered_count and not no_cache:
        _atomic_write_bytes(cache_file, json.dumps(cache_db, sort_keys=True, separators=(",", ":")).encode("utf-8"), cache_root)
    paired_files: list[str] = []
    if paired if paired is not None else bool(spec.get("paired", False)):
        slots: dict[tuple[int, tuple[int, int]], dict[str, Path]] = {}
        for c in cases:
            if (out_p / c["fname"]).is_file(): slots.setdefault((c["idx"], c["vp"]), {})[c["theme"]] = out_p / c["fname"]
        for (idx_s, (w, h)), slot in slots.items():
            if "light" in slot and "dark" in slot:
                name_s = next(c["name"] for c in cases if c["idx"] == idx_s)
                paired_files.append(compose_paired_plate(slot["light"], slot["dark"], out_p / f"{prefix}_{name_s}_{w}x{h}__paired.png").name)
    failures = [{"name": c["name"], "theme": c["theme"], "vp": f"{c['vp'][0]}x{c['vp'][1]}", **f} for c in cases for f in (c.get("result") or {}).get("failures", [])]
    if error_msg: failures.insert(0, {"check": "matrix_error", "measured": error_msg})
    all_passed = not error_msg and not failures and all((c.get("result") or {}).get("ok") for c in cases)
    return _cap_summary({"ok": all_passed, "all_passed": all_passed, "cache_hits": cache_hits, "rendered_count": rendered_count, "failures": failures[:5], "saved_files": [c["fname"] for c in cases if (out_p / c["fname"]).is_file()] + paired_files, "out_dir": str(out_p)})
