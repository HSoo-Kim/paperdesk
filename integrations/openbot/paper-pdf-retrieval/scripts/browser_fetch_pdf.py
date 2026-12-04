#!/usr/bin/env python3
"""Download a subscribed or open-access academic paper PDF via the user's browser.

Python 3.12 standard library only (no Playwright, no third-party WebSocket libs).

Supported drivers (--driver):
  auto      : Detect default/installed browser (Chrome-first -> Edge -> Chromium -> Ego Lite -> Downloads)
  chrome    : Google Chrome with dedicated profile + loopback CDP
  edge      : Microsoft Edge with dedicated profile + loopback CDP
  chromium  : Other Chromium browser (Brave, Whale, Vivaldi, Chromium, or --browser-path) via loopback CDP
  ego       : Ego Lite via `ego-browser` TaskSpace CLI
  downloads : Open URL in default browser and watch the Downloads folder for a newly saved PDF

Subcommands:
  (default) / fetch : Fetch a paper PDF by --doi / --url and verify it with verify_pdf.py
  login             : Open the dedicated Chromium profile window so the user can sign in once
  detect            : Print detected default browser, installed browsers, and recommended driver

Result codes (JSON "reason" field):
  ok | exists | challenge | needs_login | no_entitlement | verify_failed | not_found | error

Zero CAPTCHA interaction:
  Interstitial / bot-check pages are wait-only (never clicked, never solved, never evaded).
  If a challenge or institutional login page persists, the browser window is left open for the user.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import plistlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path
from typing import Any

# Ensure sibling scripts (verify_pdf.py) can be imported reliably
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import verify_pdf as verify_pdf_mod  # noqa: E402

DOI_RE = re.compile(r"(10\.\d{4,9}/[^\s\"'<>]+)", re.IGNORECASE)
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
WS_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

DEFAULT_FETCH_TIMEOUT = 120.0
DEFAULT_INTERSTITIAL_WAIT = 30.0
DEFAULT_DOWNLOADS_TIMEOUT = 180.0
MIN_PDF_BYTES = 1000


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------


def clean_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^doi:\s*", "", text, flags=re.IGNORECASE)
    text = text.rstrip(".,;)]}")
    m = DOI_RE.search(text)
    return m.group(1) if m else (text or None)


def strip_query(url: str | None) -> str:
    if not url or not isinstance(url, str):
        return ""
    return url.split("?", 1)[0].split("#", 1)[0]


def sanitize_filename_token(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")[:64] or "paper"


def safe_abs_url(raw: str | None, base: str) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw or raw.lower().startswith(("javascript:", "mailto:", "about:", "data:", "tel:")):
        return None
    try:
        joined = urllib.parse.urljoin(base, raw)
        parsed = urllib.parse.urlsplit(joined)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return joined
    except ValueError:
        return None
    return None


def default_skill_data_dir() -> Path:
    env_dir = os.environ.get("PAPER_PDF_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            return Path(local_app) / "paper-pdf-retrieval"
        return Path.home() / ".paper-pdf-retrieval"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "paper-pdf-retrieval"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser() / "paper-pdf-retrieval"
    return Path.home() / ".local" / "share" / "paper-pdf-retrieval"


def default_profile_dir() -> Path:
    env_dir = os.environ.get("PAPER_PDF_PROFILE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return default_skill_data_dir() / "browser-profile"


def default_downloads_dir() -> Path:
    env_dir = os.environ.get("PAPER_PDF_DOWNLOADS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / "Downloads"


def is_unsafe_default_browser_profile(profile_dir: Path) -> bool:
    """Guard against launching remote debugging against a system default browser profile."""
    norm = str(profile_dir.expanduser().resolve(strict=False)).replace("\\", "/").lower().rstrip("/")
    blocked_suffixes = (
        "/google/chrome/user data",
        "/microsoft/edge/user data",
        "/bravesoftware/brave-browser/user data",
        "/naver/naver whale/user data",
        "/vivaldi/user data",
        "/chromium/user data",
        "/application support/google/chrome",
        "/application support/microsoft edge",
        "/application support/bravesoftware/brave-browser",
        "/.config/google-chrome",
        "/.config/microsoft-edge",
        "/.config/chromium",
    )
    return any(norm.endswith(suffix) or f"{suffix}/" in norm for suffix in blocked_suffixes)


def emit(obj: dict[str, Any]) -> None:
    """Emit a single JSON line to stdout with query strings stripped from all URL fields."""
    sanitized = dict(obj)
    for k in ("pdf_url", "landing_url", "url"):
        if k in sanitized and isinstance(sanitized[k], str):
            sanitized[k] = strip_query(sanitized[k])
    if isinstance(sanitized.get("candidates_tried"), list):
        sanitized["candidates_tried"] = [
            strip_query(u) for u in sanitized["candidates_tried"] if isinstance(u, str)
        ]
    sys.stdout.write(json.dumps(sanitized, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Runtime browser detection (Chrome-first)
# ---------------------------------------------------------------------------


def classify_prog_id(prog_id: str | None) -> str:
    if not prog_id:
        return "unknown"
    low = prog_id.strip().lower()
    if "chrome" in low and "chromium" not in low:
        return "chrome"
    if "msedge" in low or "microsoft.edge" in low or "edgemac" in low:
        return "edge"
    if "ego" in low or "citro" in low:
        return "ego"
    if any(k in low for k in ("brave", "whale", "vivaldi", "chromium", "opera")):
        return "chromium"
    if "firefox" in low:
        return "firefox"
    if "safari" in low:
        return "safari"
    return "other"


def detect_default_browser() -> dict[str, Any]:
    """Detect the OS default HTTPS browser without launching anything."""
    if os.name == "nt":
        try:
            import winreg  # type: ignore

            key_path = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                prog_id, _ = winreg.QueryValueEx(key, "ProgId")
            return {
                "platform": "windows",
                "source": "registry:UrlAssociations\\https\\UserChoice",
                "prog_id": prog_id,
                "family": classify_prog_id(prog_id),
            }
        except OSError as exc:
            return {
                "platform": "windows",
                "source": "registry:unavailable",
                "prog_id": None,
                "family": "unknown",
                "detail": str(exc),
            }

    if sys.platform == "darwin":
        plist_path = (
            Path.home()
            / "Library"
            / "Preferences"
            / "com.apple.LaunchServices"
            / "com.apple.launchservices.secure.plist"
        )
        if plist_path.is_file():
            try:
                with open(plist_path, "rb") as fh:
                    data = plistlib.load(fh)
                for handler in data.get("LSHandlers") or []:
                    if str(handler.get("LSHandlerURLScheme") or "").lower() == "https":
                        bundle_id = handler.get("LSHandlerRoleAll") or handler.get("LSHandlerRoleViewer")
                        return {
                            "platform": "macos",
                            "source": "launchservices",
                            "prog_id": bundle_id,
                            "family": classify_prog_id(bundle_id),
                        }
            except Exception as exc:
                return {
                    "platform": "macos",
                    "source": "launchservices:error",
                    "prog_id": None,
                    "family": "unknown",
                    "detail": str(exc),
                }
        return {
            "platform": "macos",
            "source": "launchservices:not_found",
            "prog_id": None,
            "family": "unknown",
        }

    # Linux / other POSIX
    xdg = shutil.which("xdg-settings")
    if xdg:
        try:
            proc = subprocess.run(
                [xdg, "get", "default-web-browser"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            desktop = (proc.stdout or "").strip()
            if desktop:
                return {
                    "platform": sys.platform,
                    "source": "xdg-settings",
                    "prog_id": desktop,
                    "family": classify_prog_id(desktop),
                }
        except Exception:
            pass
    return {
        "platform": sys.platform,
        "source": "none",
        "prog_id": None,
        "family": "unknown",
    }


def _first_existing(candidates: list[str | Path]) -> str | None:
    for item in candidates:
        if not item:
            continue
        p = Path(item)
        if p.is_file():
            return str(p)
    return None


def find_installed_browsers() -> dict[str, str | None]:
    """Discover installed Chromium-based browsers and ego-browser CLI."""
    chrome_candidates: list[str | Path] = []
    edge_candidates: list[str | Path] = []
    chromium_candidates: list[str | Path] = []

    if os.name == "nt":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")

        chrome_candidates.extend(
            [
                Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
                Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
                Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe"
                if local_app
                else "",
            ]
        )
        edge_candidates.extend(
            [
                Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
                if local_app
                else "",
            ]
        )
        chromium_candidates.extend(
            [
                Path(pf) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
                Path(pf86) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
                Path(local_app) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"
                if local_app
                else "",
                Path(pf) / "Naver" / "Naver Whale" / "Application" / "whale.exe",
                Path(pf86) / "Naver" / "Naver Whale" / "Application" / "whale.exe",
                Path(local_app) / "Vivaldi" / "Application" / "vivaldi.exe" if local_app else "",
                Path(pf) / "Vivaldi" / "Application" / "vivaldi.exe",
            ]
        )
    elif sys.platform == "darwin":
        chrome_candidates.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        edge_candidates.append("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
        chromium_candidates.extend(
            [
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/Applications/Whale.app/Contents/MacOS/Whale",
                "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    else:
        for cmd in ("google-chrome", "google-chrome-stable", "chrome"):
            found = shutil.which(cmd)
            if found:
                chrome_candidates.append(found)
        for cmd in ("microsoft-edge", "microsoft-edge-stable", "msedge"):
            found = shutil.which(cmd)
            if found:
                edge_candidates.append(found)
        for cmd in ("brave-browser", "chromium", "chromium-browser", "vivaldi"):
            found = shutil.which(cmd)
            if found:
                chromium_candidates.append(found)

    # Also check PATH on Windows/macOS
    for cmd in ("chrome", "google-chrome"):
        w = shutil.which(cmd)
        if w:
            chrome_candidates.append(w)
    for cmd in ("msedge", "microsoft-edge"):
        w = shutil.which(cmd)
        if w:
            edge_candidates.append(w)
    for cmd in ("brave", "whale", "vivaldi", "chromium"):
        w = shutil.which(cmd)
        if w:
            chromium_candidates.append(w)

    return {
        "chrome": _first_existing(chrome_candidates),
        "edge": _first_existing(edge_candidates),
        "chromium": _first_existing(chromium_candidates),
        "ego": shutil.which("ego-browser"),
    }


def detect_browsers() -> dict[str, Any]:
    default_info = detect_default_browser()
    installed = find_installed_browsers()
    family = default_info.get("family", "unknown")

    recommended = "downloads"
    if family in ("chrome", "edge", "chromium", "ego") and installed.get(family):
        recommended = family
    else:
        for cand in ("chrome", "edge", "chromium", "ego"):
            if installed.get(cand):
                recommended = cand
                break

    return {
        "default_browser": default_info,
        "installed": installed,
        "recommended_driver": recommended,
        "default_profile_dir": str(default_profile_dir()),
        "default_downloads_dir": str(default_downloads_dir()),
    }


def resolve_driver(
    requested: str,
    browser_path: str | None = None,
) -> tuple[str, str | None, dict[str, Any]]:
    info = detect_browsers()
    installed = info["installed"]

    if browser_path:
        if requested in ("auto", "chrome", "edge", "chromium"):
            driver = "chromium" if requested == "auto" else requested
            return (driver, browser_path, info)

    if requested == "downloads":
        return ("downloads", None, info)
    if requested == "ego":
        return ("ego", installed.get("ego"), info)
    if requested in ("chrome", "edge", "chromium"):
        return (requested, installed.get(requested), info)

    # requested == "auto"
    rec = info["recommended_driver"]
    return (rec, installed.get(rec), info)


# ---------------------------------------------------------------------------
# Pure-stdlib RFC 6455 WebSocket & CDP client
# ---------------------------------------------------------------------------


class WebSocketError(RuntimeError):
    """WebSocket transport error."""


class WebSocketClosed(WebSocketError):
    """WebSocket peer closed the connection."""


class CDPError(RuntimeError):
    """Chrome DevTools Protocol error response."""


class SimpleWebSocket:
    """Minimal RFC 6455 WebSocket client over stdlib TCP socket (loopback CDP)."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        parsed = urllib.parse.urlsplit(ws_url)
        if parsed.scheme != "ws":
            raise WebSocketError(f"Only ws:// loopback URLs are supported, got: {parsed.scheme}")
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._buf = bytearray()
        self._closed = False
        self._handshake(host, port, path)

    def _handshake(self, host: str, port: int, path: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        expected_accept = base64.b64encode(
            hashlib.sha1((key + WS_MAGIC_GUID).encode("ascii")).digest()
        ).decode("ascii")

        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        ).encode("ascii")
        self._sock.sendall(req)

        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise WebSocketError("Connection closed during WebSocket handshake.")
            self._buf.extend(chunk)
            if len(self._buf) > 65536:
                raise WebSocketError("WebSocket handshake header too large.")

        header_end = self._buf.index(b"\r\n\r\n")
        header_raw = bytes(self._buf[:header_end]).decode("iso-8859-1", errors="replace")
        del self._buf[: header_end + 4]

        lines = header_raw.split("\r\n")
        if not lines or " 101 " not in lines[0]:
            raise WebSocketError(f"WebSocket upgrade failed: {lines[0] if lines else 'empty'}")

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        accept = headers.get("sec-websocket-accept")
        if accept != expected_accept:
            raise WebSocketError("Invalid Sec-WebSocket-Accept header in handshake.")

    def _read_exact(self, n: int, deadline: float) -> bytes:
        while len(self._buf) < n:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out reading from WebSocket.")
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(min(65536, max(4096, n - len(self._buf))))
            except socket.timeout as exc:
                raise TimeoutError("Timed out reading from WebSocket.") from exc
            if not chunk:
                raise WebSocketClosed("WebSocket connection closed by peer.")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self._closed:
            raise WebSocketClosed("Cannot send on closed WebSocket.")
        mask_key = os.urandom(4)
        length = len(payload)
        header = bytearray()
        header.append(0x80 | (opcode & 0x0F))
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask_key)

        masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self, timeout: float = 30.0) -> str:
        deadline = time.monotonic() + timeout
        fragments: list[bytes] = []
        message_opcode: int | None = None

        while True:
            head = self._read_exact(2, deadline)
            b1, b2 = head[0], head[1]
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F

            if length == 126:
                length = struct.unpack("!H", self._read_exact(2, deadline))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8, deadline))[0]

            mask_key = self._read_exact(4, deadline) if masked else b""
            payload = self._read_exact(length, deadline) if length > 0 else b""
            if masked:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

            if opcode == 0x8:  # close
                self._closed = True
                raise WebSocketClosed("WebSocket close frame received.")
            if opcode == 0x9:  # ping
                try:
                    self._send_frame(0xA, payload)
                except OSError:
                    pass
                continue
            if opcode == 0xA:  # pong
                continue

            if opcode in (0x1, 0x2):
                message_opcode = opcode
                fragments = [payload]
            elif opcode == 0x0:
                if message_opcode is None:
                    continue
                fragments.append(payload)
            else:
                continue

            if fin:
                full = b"".join(fragments)
                return full.decode("utf-8", errors="replace")

    def close(self) -> None:
        if not self._closed:
            try:
                self._send_frame(0x8, b"")
            except (OSError, WebSocketError):
                pass
            self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass


class CDPClient:
    """Thin Chrome DevTools Protocol client over SimpleWebSocket."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        self.ws_url = ws_url
        self._ws = SimpleWebSocket(ws_url, timeout=timeout)
        self._next_id = 1
        self.events: list[dict[str, Any]] = []

    def close(self) -> None:
        self._ws.close()

    def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        msg_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"id": msg_id, "method": method}
        if params:
            payload["params"] = params
        if session_id:
            payload["sessionId"] = session_id

        self._ws.send_text(json.dumps(payload))
        deadline = time.monotonic() + timeout

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"CDP timeout waiting for response to {method}")
            raw = self._ws.recv_text(timeout=remaining)
            msg = json.loads(raw)
            if "id" in msg and msg["id"] == msg_id:
                if "error" in msg:
                    err = msg["error"]
                    raise CDPError(f"{method}: {err.get('message', err)}")
                return msg.get("result") or {}
            if "method" in msg:
                self.events.append(msg)

    def pop_event(self, method: str, predicate: Any = None) -> dict[str, Any] | None:
        for idx, ev in enumerate(self.events):
            if ev.get("method") == method:
                if predicate is None or predicate(ev.get("params") or {}):
                    return self.events.pop(idx)
        return None

    def wait_for_event(
        self,
        method: str,
        *,
        predicate: Any = None,
        timeout: float = 15.0,
    ) -> dict[str, Any] | None:
        existing = self.pop_event(method, predicate)
        if existing is not None:
            return existing

        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                raw = self._ws.recv_text(timeout=remaining)
            except TimeoutError:
                return None
            msg = json.loads(raw)
            if "method" in msg:
                if msg["method"] == method and (
                    predicate is None or predicate(msg.get("params") or {})
                ):
                    return msg
                self.events.append(msg)

    def evaluate_js(
        self,
        expression: str,
        *,
        await_promise: bool = True,
        timeout: float = 30.0,
    ) -> Any:
        res = self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": True,
            },
            timeout=timeout,
        )
        if "exceptionDetails" in res:
            details = res["exceptionDetails"]
            exc_text = (
                (details.get("exception") or {}).get("description")
                or details.get("text")
                or "JS exception"
            )
            raise CDPError(f"Runtime.evaluate exception: {exc_text}")
        result_obj = res.get("result") or {}
        return result_obj.get("value")

    def call_function(
        self,
        fn_source: str,
        *args: Any,
        await_promise: bool = True,
        timeout: float = 30.0,
    ) -> Any:
        args_json = ", ".join(json.dumps(a, ensure_ascii=False) for a in args)
        expr = f"({fn_source})({args_json})"
        return self.evaluate_js(expr, await_promise=await_promise, timeout=timeout)

    def capture_screenshot(self, timeout: float = 15.0) -> bytes | None:
        try:
            res = self.send("Page.captureScreenshot", {"format": "png"}, timeout=timeout)
            data = res.get("data")
            if isinstance(data, str) and data:
                return base64.b64decode(data)
        except Exception:
            return None
        return None


# ---------------------------------------------------------------------------
# Shared page inspection, classification & candidate discovery
# ---------------------------------------------------------------------------

JS_INSPECT_PAGE = r"""(doi) => {
  const url = location.href;
  const title = document.title || "";
  const contentType = document.contentType || "";
  const bodyText = (document.body?.innerText || "").slice(0, 12000);
  const metaRefresh =
    document.querySelector('meta[http-equiv="refresh" i]')?.getAttribute("content") || "";
  const citationPdf =
    document.querySelector('meta[name="citation_pdf_url" i]')?.getAttribute("content") ||
    document.querySelector('meta[name="citation_fulltext_pdf_url" i]')?.getAttribute("content") ||
    "";

  const challengeNodes = document.querySelectorAll(
    'iframe[src*="challenges.cloudflare.com"], iframe[src*="recaptcha"], iframe[src*="hcaptcha"], ' +
    'iframe[src*="turnstile"], #challenge-running, #challenge-form, #cf-challenge-running, ' +
    '.cf-turnstile, .g-recaptcha, .h-captcha, altcha-widget, [data-sitekey]'
  );
  const hasChallengeWidget = challengeNodes.length > 0;
  const htmlHead = (document.documentElement?.outerHTML || "").slice(0, 4000);
  const hasCraftPdfChallenge = /\/craft\/challenge\/pdf/i.test(htmlHead);

  const passwordInputs = [...document.querySelectorAll('input[type="password"]')].filter((el) => {
    const style = window.getComputedStyle ? window.getComputedStyle(el) : null;
    if (style && (style.display === "none" || style.visibility === "hidden")) return false;
    return true;
  });
  const hasPasswordInput = passwordInputs.length > 0;

  const institutionLabels = [...document.querySelectorAll('[aria-label]')]
    .map((el) => (el.getAttribute("aria-label") || "").trim())
    .filter((lbl) => /institution|access provided|brought to you by|university|library|subscribed/i.test(lbl))
    .slice(0, 5);

  const anchors = [...document.querySelectorAll("a[href]")].map((a) => ({
    href: a.href || "",
    text: (a.innerText || a.textContent || "").replace(/\s+/g, " ").trim().slice(0, 120),
    aria: (a.getAttribute("aria-label") || a.getAttribute("title") || "").trim().slice(0, 120),
    cls: (a.className && typeof a.className === "string" ? a.className : "").slice(0, 120),
  }));

  const iframes = [...document.querySelectorAll("iframe[src], embed[src], object[data]")].map((el) => ({
    tag: el.tagName.toLowerCase(),
    src: el.src || el.data || el.getAttribute("src") || el.getAttribute("data") || "",
    type: el.getAttribute("type") || "",
  }));

  let sdPdfUrls = [];
  if (/sciencedirect\.com/i.test(location.hostname)) {
    const scripts = [...document.querySelectorAll('script[type="application/json"], script')];
    for (const s of scripts) {
      const txt = s.textContent || "";
      if (txt.length > 500000) continue;
      if (txt.includes("pdfft") || txt.includes("pdf.sciencedirectassets.com")) {
        const m1 = txt.match(/https?:\/\/pdf\.sciencedirectassets\.com\/[^"'\\\s<>]+/g);
        if (m1) sdPdfUrls.push(...m1);
        const m2 = txt.match(/\/science\/article\/pii\/[A-Z0-9]+\/pdfft[^"'\\\s<>]*/gi);
        if (m2) sdPdfUrls.push(...m2);
        const m3 = txt.match(/"pdfDownload"\s*:\s*\{[^}]*?"urlMetadata"[^}]*?\}/g);
        if (m3) {
          for (const block of m3) {
            const pathM = block.match(/"path"\s*:\s*"([^"]+)"/);
            if (pathM) sdPdfUrls.push(pathM[1]);
          }
        }
      }
    }
  }

  return {
    url,
    origin: location.origin,
    hostname: location.hostname,
    pathname: location.pathname,
    title,
    contentType,
    bodyText,
    metaRefresh,
    citationPdf,
    hasChallengeWidget,
    hasCraftPdfChallenge,
    hasPasswordInput,
    institutionLabels,
    anchors: anchors.slice(0, 400),
    iframes: iframes.slice(0, 20),
    sdPdfUrls: [...new Set(sdPdfUrls)].slice(0, 10),
  };
}"""

JS_FETCH_PDF_IN_PAGE = r"""async (url) => {
  try {
    const resp = await fetch(url, { credentials: "include", redirect: "follow" });
    const status = resp.status;
    const ct = resp.headers.get("content-type") || "";
    const finalUrl = resp.url || url;
    const buf = new Uint8Array(await resp.arrayBuffer());
    const headLen = Math.min(buf.length, 1024);
    let headStr = "";
    for (let i = 0; i < headLen; i++) headStr += String.fromCharCode(buf[i]);
    const isPdf = headStr.includes("%PDF-") && buf.length > 1000;

    if (isPdf) {
      let bin = "";
      for (let i = 0; i < buf.length; i += 0x8000) {
        bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
      }
      return {
        ok: true,
        isPdf: true,
        status,
        ct,
        finalUrl,
        size: buf.length,
        b64: btoa(bin),
      };
    }

    const textBytes = buf.subarray(0, Math.min(buf.length, 200000));
    let html = "";
    try {
      html = new TextDecoder("utf-8", { fatal: false }).decode(textBytes);
    } catch {
      for (let i = 0; i < textBytes.length; i++) html += String.fromCharCode(textBytes[i]);
    }

    const revealed = [];
    const metaM = html.match(/<meta[^>]+http-equiv\s*=\s*["']?refresh["']?[^>]+content\s*=\s*["'][^"']*url\s*=\s*([^"';\s>]+)/i);
    if (metaM) revealed.push(metaM[1]);

    const sdM = html.match(/https?:\/\/pdf\.sciencedirectassets\.com\/[^"'\s<>\\]+/gi);
    if (sdM) revealed.push(...sdM);

    const iframeRe = /<(?:iframe|embed|object)[^>]+(?:src|data)\s*=\s*["']([^"']+)["']/gi;
    let im;
    while ((im = iframeRe.exec(html)) !== null) {
      const s = im[1];
      if (/pdf|stampPDF|getPDF|sciencedirectassets|blob:/i.test(s) && !/^javascript:/i.test(s)) {
        revealed.push(s);
      }
    }

    const jsLocRe = /(?:window\.location(?:\.href)?|location\.href|location\.replace)\s*(?:=|\()\s*["']([^"']+)["']/gi;
    let jm;
    while ((jm = jsLocRe.exec(html)) !== null) {
      if (/pdf|sciencedirectassets|stamp|download/i.test(jm[1])) {
        revealed.push(jm[1]);
      }
    }

    const isChallenge =
      /just a moment|verify you are human|checking your browser|challenges\.cloudflare\.com|cf-turnstile|g-recaptcha|h-captcha|\/craft\/challenge\/pdf/i.test(
        html.slice(0, 8000)
      );
    const isLogin =
      /shibboleth|openathens|ezproxy|single sign-on|saml|input[^>]+type=["']password["']/i.test(
        html.slice(0, 12000)
      );
    const isPaywall =
      status === 401 ||
      status === 403 ||
      /purchase pdf|get access|buy this article|institutional login|access through your institution|sign in to view/i.test(
        html.slice(0, 12000)
      );

    return {
      ok: false,
      isPdf: false,
      status,
      ct,
      finalUrl,
      size: buf.length,
      revealed: [...new Set(revealed)].slice(0, 8),
      isChallenge,
      isLogin,
      isPaywall,
      snippet: html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 300),
    };
  } catch (err) {
    return {
      ok: false,
      isPdf: false,
      fetchError: String(err).slice(0, 200),
    };
  }
}"""

JS_CLICK_DOWNLOAD_CONTROL = r"""() => {
  const candidates = [...document.querySelectorAll("a, button")];
  const scored = [];
  for (const el of candidates) {
    // Strictly never click anything inside or resembling a bot-check / CAPTCHA control
    if (el.closest('.cf-turnstile, .g-recaptcha, .h-captcha, #challenge-form, #challenge-running, altcha-widget')) {
      continue;
    }
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const text = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
    const aria = (el.getAttribute("aria-label") || el.getAttribute("title") || "").trim();
    const href = el.getAttribute("href") || "";
    const combo = `${text} ${aria}`.trim();
    if (/captcha|human|robot|verify|challenge|cloudflare|supplementary|supplement|appendix|citation|help|faq|permission/i.test(combo + " " + href)) {
      continue;
    }

    let score = 0;
    if (/^(download|view)\s+pdf$/i.test(text)) score = 100;
    else if (/download\s+pdf/i.test(combo)) score = 90;
    else if (/view\s+pdf/i.test(combo)) score = 85;
    else if (/pdfft|pdfdirect|\/doi\/pdf\/|\/content\/pdf\/|stamp\.jsp/i.test(href)) score = 80;
    else if (/\bpdf\b/i.test(combo) && text.length < 30) score = 60;

    if (score > 0) {
      scored.push({ el, score, text, href });
    }
  }
  scored.sort((a, b) => b.score - a.score);
  if (!scored.length) return null;
  const best = scored[0];
  best.el.click();
  return {
    clicked: true,
    text: best.text.slice(0, 80),
    href: best.href,
  };
}"""


def parse_meta_refresh_url(meta_refresh: str | None, base_url: str) -> str | None:
    if not meta_refresh:
        return None
    m = re.search(r"url\s*=\s*['\"]?([^'\";\s]+)['\"]?", meta_refresh, re.IGNORECASE)
    if not m:
        return None
    return safe_abs_url(m.group(1), base_url)


def detect_challenge(info: dict[str, Any]) -> str | None:
    title = (info.get("title") or "").strip()
    body = (info.get("bodyText") or "").strip()
    if info.get("hasCraftPdfChallenge"):
        return "elsevier:craft_pdf_challenge"

    if re.search(
        r"just a moment|verify you are human|checking your browser|attention required|"
        r"human verification|are you a robot|security check|ddos-guard|bot protection|"
        r"please wait\.\.\.",
        title,
        re.IGNORECASE,
    ):
        return f"title:{title[:80]}"

    if len(body) < 3000 and re.search(
        r"verify you are human|checking your browser before accessing|just a moment\.\.\.|"
        r"performing security verification|enable javascript and cookies to continue|"
        r"please stand by, while we are checking your browser|"
        r"why do i have to complete a captcha|confirm you are human|"
        r"verify that you are not a robot",
        body,
        re.IGNORECASE,
    ):
        return "body:challenge_interstitial"

    if info.get("hasChallengeWidget") and len(body) < 2500:
        if len(body) < 400 or re.search(
            r"captcha|cloudflare|turnstile|human|robot|verify|security|blocked|challenge",
            body,
            re.IGNORECASE,
        ):
            return "widget:challenge_detected"

    return None


def detect_login_page(info: dict[str, Any]) -> str | None:
    """Detect institutional SSO, library proxy, IdP, 2FA, or dedicated publisher login pages."""
    url = (info.get("url") or "").lower()
    host = (info.get("hostname") or "").lower()
    path = (info.get("pathname") or "").lower()
    title = (info.get("title") or "").strip()
    body = (info.get("bodyText") or "").strip()

    # Dedicated SSO / IdP / library proxy hosts & paths
    if re.search(
        r"(^|\.)(idp\.|sso\.|login\.microsoftonline\.com|accounts\.google\.com|okta\.com|"
        r"openathens\.net|wayf\.|seamlessaccess\.org|id\.elsevier\.com|iam\.atypon\.com)",
        host,
    ):
        return f"sso_host:{host}"

    if re.search(
        r"/(shibboleth|idp/|sso/|saml|cas/login|ezproxy|openathens|wayf|oauth2?/authorize|"
        r"action/ssostart|login\b|signin\b|sign-in\b)",
        path,
    ):
        # Confirm it's not just an article URL containing the word "login"
        if not info.get("citationPdf"):
            return f"sso_path:{path[:80]}"

    # Visible password field on a non-article page (no citation_pdf_url)
    if info.get("hasPasswordInput") and not info.get("citationPdf"):
        if re.search(
            r"sign in|log in|login|password|single sign-on|shibboleth|openathens|ezproxy|"
            r"institutional|two-factor|2fa|mfa|verification code|로그인|인증",
            f"{title}\n{body[:2000]}",
            re.IGNORECASE,
        ):
            return "form:password_login"

    # Dedicated 2FA / MFA / institutional picker page without article content
    if not info.get("citationPdf") and len(body) < 2500:
        if re.search(
            r"enter your institutional|select your institution|single sign-on|"
            r"two-factor authentication|enter verification code|approve sign in|"
            r"openathens login|shibboleth identity provider|ezproxy login",
            f"{title}\n{body}",
            re.IGNORECASE,
        ):
            return "page:sso_or_mfa"

    return None


def detect_not_found(info: dict[str, Any]) -> str | None:
    title = (info.get("title") or "").strip()
    body = (info.get("bodyText") or "").strip()
    if re.search(r"doi not found|404\b|page not found|article not found", title, re.IGNORECASE):
        return f"title:{title[:80]}"
    if len(body) < 2000 and re.search(
        r"doi not found|cannot be found in the doi system|404 not found|"
        r"the page you requested could not be found",
        body,
        re.IGNORECASE,
    ):
        return "body:not_found"
    return None


def analyze_access(info: dict[str, Any]) -> dict[str, Any]:
    inst = " | ".join(info.get("institutionLabels") or [])
    text = f"{info.get('title') or ''}\n{inst}\n{info.get('bodyText') or ''}"

    positive_matches = [
        m.group(0).strip()
        for m in re.finditer(
            r"(Access provided by[^\n]{0,80}|Access through[^\n]{0,80}|"
            r"Brought to you by[^\n]{0,80}|You have full text access[^\n]{0,60}|"
            r"You have access[^\n]{0,60}|Full text access|Full Access|Free Access|"
            r"Open Access|Institutional Access)",
            text,
            re.IGNORECASE,
        )
    ]

    paywall_matches = [
        m.group(0).strip()
        for m in re.finditer(
            r"(Get Access|Purchase PDF|Purchase this article|Purchase access|"
            r"Buy this article|Buy article|Rent this article|Purchase Instant Access|"
            r"Access through your institution|Log in via an institution|"
            r"Sign in to view full text|Subscribe to journal|Get full text access|"
            r"Institutional Login)",
            text,
            re.IGNORECASE,
        )
    ]

    has_positive = any(
        re.search(
            r"access provided by|brought to you by|you have full text access|"
            r"you have access|full text access|full access|free access|open access",
            m,
            re.IGNORECASE,
        )
        for m in positive_matches
    )
    has_paywall = any(
        re.search(
            r"get access|purchase|buy this article|buy article|rent this article|"
            r"access through your institution|log in via an institution|"
            r"sign in to view full text|subscribe to journal",
            m,
            re.IGNORECASE,
        )
        for m in paywall_matches
    )

    seen: list[str] = []
    for item in positive_matches + paywall_matches:
        if item not in seen:
            seen.append(item)
        if len(seen) >= 8:
            break

    return {
        "hasPositive": has_positive,
        "hasPaywall": has_paywall,
        "accessText": " | ".join(seen),
    }


def is_legit_redirect_page(info: dict[str, Any]) -> bool:
    host = (info.get("hostname") or "").lower()
    title = (info.get("title") or "").strip().lower()
    body_len = len((info.get("bodyText") or "").strip())
    ct = (info.get("contentType") or "").lower()
    if parse_meta_refresh_url(info.get("metaRefresh"), info.get("url") or ""):
        return True
    if host in ("doi.org", "dx.doi.org", "linkinghub.elsevier.com"):
        return True
    if title in ("redirecting", "redirecting...", "") and body_len < 250 and "pdf" not in ct:
        return True
    return False


def build_pdf_candidates(info: dict[str, Any], doi: str) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    base = info.get("url") or ""
    origin = info.get("origin") or ""
    host = (info.get("hostname") or "").lower()
    path = info.get("pathname") or ""
    anchors = info.get("anchors") or []

    def add(raw_url: str | None, source: str, priority: int) -> None:
        abs_url = safe_abs_url(raw_url, base)
        if not abs_url or abs_url in seen:
            return
        seen.add(abs_url)
        candidates.append({"url": abs_url, "source": source, "priority": priority})

    # 1. meta[name=citation_pdf_url]
    if info.get("citationPdf"):
        add(info["citationPdf"], "meta_citation_pdf_url", 10)

    # 2a. Atypon / ASCE / Taylor & Francis / SAGE / ACS / SIAM / ACM / Annual Reviews
    if (
        re.search(
            r"ascelibrary\.org|tandfonline\.com|sagepub\.com|pubs\.acs\.org|"
            r"epubs\.siam\.org|liebertpub\.com|annualreviews\.org|dl\.acm\.org",
            host,
            re.IGNORECASE,
        )
        or re.search(r"/doi/(abs|full|epdf)?/", path, re.IGNORECASE)
    ):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"/doi/pdf/", href, re.IGNORECASE):
                add(href, "publisher_atypon_anchor", 20)
            if re.search(r"/doi/epdf/", href, re.IGNORECASE):
                add(
                    re.sub(r"/doi/epdf/", "/doi/pdf/", href, flags=re.IGNORECASE),
                    "publisher_epdf_to_pdf",
                    21,
                )
        if doi and re.search(
            r"ascelibrary\.org|tandfonline\.com|sagepub\.com|dl\.acm\.org",
            host,
            re.IGNORECASE,
        ):
            add(f"{origin}/doi/pdf/{doi}?download=true", "publisher_atypon_doi_dl", 22)
            add(f"{origin}/doi/pdf/{doi}", "publisher_atypon_doi", 23)

    # 2b. Wiley
    if re.search(r"onlinelibrary\.wiley\.com", host, re.IGNORECASE):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"/doi/pdfdirect/", href, re.IGNORECASE):
                add(href, "publisher_wiley_anchor", 20)
            if re.search(r"/doi/epdf/", href, re.IGNORECASE):
                add(
                    re.sub(r"/doi/epdf/", "/doi/pdfdirect/", href, flags=re.IGNORECASE),
                    "publisher_wiley_epdf",
                    21,
                )
        if doi:
            add(f"{origin}/doi/pdfdirect/{doi}?download=true", "publisher_wiley_pdfdirect_dl", 22)
            add(f"{origin}/doi/pdfdirect/{doi}", "publisher_wiley_pdfdirect", 23)
            add(f"{origin}/doi/pdf/{doi}", "publisher_wiley_pdf", 24)

    # 2c. Springer / Nature
    if re.search(r"link\.springer\.com|springeropen\.com|biomedcentral\.com", host, re.IGNORECASE):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"/content/pdf/", href, re.IGNORECASE):
                add(href, "publisher_springer_anchor", 20)
        if doi:
            add(f"{origin}/content/pdf/{doi}.pdf", "publisher_springer_pattern", 22)

    if re.search(r"nature\.com", host, re.IGNORECASE):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"/articles/[^/]+\.pdf", href, re.IGNORECASE):
                add(href, "publisher_nature_anchor", 20)
        nm = re.search(r"/articles/([^/?#]+)", path, re.IGNORECASE)
        if nm:
            add(f"{origin}/articles/{nm.group(1)}.pdf", "publisher_nature_pattern", 22)

    # 2d. ScienceDirect (Elsevier)
    if re.search(r"sciencedirect\.com", host, re.IGNORECASE):
        for u in info.get("sdPdfUrls") or []:
            add(u, "publisher_sd_json", 19)
        for a in anchors:
            href = a.get("href") or ""
            text = a.get("text") or ""
            combo = f"{text} {a.get('aria') or ''}"
            if re.search(r"pdfft|pdf\.sciencedirectassets\.com", href, re.IGNORECASE):
                add(href, "publisher_sd_pdfft", 20)
            elif re.match(r"^(view|download)\s+pdf$", text, re.IGNORECASE) or re.search(
                r"(view|download)\s+pdf", combo, re.IGNORECASE
            ):
                add(href, "publisher_sd_link", 21)
        pii_m = re.search(r"/pii/([A-Z0-9]+)", path, re.IGNORECASE)
        if pii_m:
            add(
                f"{origin}/science/article/pii/{pii_m.group(1)}/pdfft?isDTMRedir=true&download=true",
                "publisher_sd_pii_pdfft",
                25,
            )

    # 2e. IEEE Xplore
    if re.search(r"ieeexplore\.ieee\.org", host, re.IGNORECASE):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"/stamp/stamp\.jsp|stampPDF/getPDF\.jsp", href, re.IGNORECASE):
                add(href, "publisher_ieee_stamp", 20)
        doc_m = re.search(r"/document/(\d+)", path, re.IGNORECASE)
        if doc_m:
            add(f"{origin}/stamp/stamp.jsp?tp=&arnumber={doc_m.group(1)}", "publisher_ieee_pattern", 22)

    # 2f. MDPI / Frontiers / PLOS / arXiv
    if re.search(r"mdpi\.com|frontiersin\.org|plos\.org|arxiv\.org", host, re.IGNORECASE):
        for a in anchors:
            href = a.get("href") or ""
            if re.search(r"\.pdf(\?|$)|/pdf(/|\?|$)|type=printable", href, re.IGNORECASE):
                add(href, "publisher_oa_direct", 20)
        if re.search(r"mdpi\.com", host, re.IGNORECASE) and not re.search(r"/pdf\b", path, re.IGNORECASE):
            add(f"{origin}{path.rstrip('/')}/pdf", "publisher_mdpi_pattern", 23)

    # 3. Fallback: same-root anchor whose href or label mentions PDF
    bad_re = re.compile(
        r"supplementary|supplement|appendix|guideline|instruction|privacy|terms|"
        r"cookie|help|faq|adobe|acrobat|citation|bibtex|ris|export|permissions|"
        r"reprints|erratum|corrigendum",
        re.IGNORECASE,
    )
    host_root = re.sub(r"^www\.", "", host)
    for a in anchors:
        href = a.get("href") or ""
        if not href:
            continue
        parsed = urllib.parse.urlsplit(href)
        ahost = (parsed.hostname or "").lower()
        if not ahost:
            continue
        ahost_root = re.sub(r"^www\.", "", ahost)
        same_root = (
            ahost == host
            or ahost.endswith("." + host_root)
            or host.endswith("." + ahost_root)
            or bool(re.search(r"sciencedirectassets\.com", ahost, re.IGNORECASE))
        )
        if not same_root:
            continue
        label = f"{a.get('text') or ''} {a.get('aria') or ''}".strip()
        if bad_re.search(label) or bad_re.search(parsed.path):
            continue
        if re.search(r"pdf", f"{parsed.path}?{parsed.query}", re.IGNORECASE) or re.search(
            r"\bpdf\b", label, re.IGNORECASE
        ):
            normalized_href = (
                re.sub(r"/epdf/", "/pdf/", href, flags=re.IGNORECASE)
                if re.search(r"/epdf/", href, re.IGNORECASE)
                else href
            )
            add(normalized_href, "fallback_anchor", 40)

    candidates.sort(key=lambda c: c["priority"])
    return candidates[:10]


# ---------------------------------------------------------------------------
# Chromium CDP launcher & driver
# ---------------------------------------------------------------------------


def _pick_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_get_json_loopback(url: str, timeout: float = 2.0, method: str = "GET") -> Any:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method=method)
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _read_active_cdp_port(profile_dir: Path) -> int | None:
    port_file = profile_dir / "DevToolsActivePort"
    if not port_file.is_file():
        return None
    try:
        lines = port_file.read_text(encoding="utf-8", errors="replace").splitlines()
        if lines and lines[0].strip().isdigit():
            port = int(lines[0].strip())
            if 1 <= port <= 65535:
                return port
    except OSError:
        return None
    return None


def _is_cdp_port_alive(port: int) -> bool:
    try:
        data = _http_get_json_loopback(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return isinstance(data, dict) and bool(data.get("webSocketDebuggerUrl"))
    except Exception:
        return False


def launch_dedicated_chromium(
    browser_exe: str,
    profile_dir: Path,
    *,
    start_url: str = "about:blank",
    reuse_existing: bool = True,
    wait_ready_seconds: float = 15.0,
) -> tuple[int, subprocess.Popen[Any] | None]:
    """Launch (or reuse) a dedicated Chromium profile bound to 127.0.0.1 CDP."""
    if is_unsafe_default_browser_profile(profile_dir):
        raise RuntimeError(
            f"Refusing to launch remote debugging on a system default browser profile: {profile_dir}"
        )

    profile_dir.mkdir(parents=True, exist_ok=True)

    if reuse_existing:
        existing_port = _read_active_cdp_port(profile_dir)
        if existing_port and _is_cdp_port_alive(existing_port):
            return (existing_port, None)

    port = _pick_free_loopback_port()
    cmd = [
        browser_exe,
        f"--user-data-dir={str(profile_dir)}",
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        "--no-first-run",
        "--no-default-browser-check",
        start_url,
    ]

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    deadline = time.monotonic() + wait_ready_seconds
    while time.monotonic() < deadline:
        if _is_cdp_port_alive(port):
            return (port, proc)
        if proc.poll() is not None:
            # Browser process may have handed off to an existing instance using the same profile
            reused = _read_active_cdp_port(profile_dir)
            if reused and _is_cdp_port_alive(reused):
                return (reused, None)
            break
        time.sleep(0.25)

    raise RuntimeError(
        f"Chromium did not expose CDP on 127.0.0.1:{port} within {wait_ready_seconds:g}s."
    )


def _create_cdp_page_target(cdp_http_base: str) -> tuple[str, str | None]:
    """Open a fresh page tab on a running CDP HTTP endpoint and return (ws_url, target_id)."""
    base = cdp_http_base.rstrip("/")
    # Chrome 115+ prefers PUT /json/new; older / fake servers may accept GET /json/new
    for method in ("PUT", "GET"):
        try:
            data = _http_get_json_loopback(f"{base}/json/new?about:blank", timeout=5.0, method=method)
            if isinstance(data, dict) and data.get("webSocketDebuggerUrl"):
                return (str(data["webSocketDebuggerUrl"]), data.get("id"))
        except Exception:
            continue

    # Fallback: attach to first existing page target
    targets = _http_get_json_loopback(f"{base}/json/list", timeout=5.0)
    if isinstance(targets, list):
        for t in targets:
            if isinstance(t, dict) and t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                return (str(t["webSocketDebuggerUrl"]), t.get("id"))
    raise RuntimeError(f"Could not obtain a page target WebSocket URL from {base}")


def _close_cdp_target(cdp_http_base: str, target_id: str | None) -> None:
    if not target_id:
        return
    base = cdp_http_base.rstrip("/")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"{base}/json/close/{urllib.parse.quote(target_id)}", method="GET")
        with opener.open(req, timeout=2.0):
            pass
    except Exception:
        pass


def _close_cdp_browser(cdp_http_base: str) -> None:
    try:
        ver = _http_get_json_loopback(f"{cdp_http_base.rstrip('/')}/json/version", timeout=2.0)
        browser_ws = ver.get("webSocketDebuggerUrl")
        if browser_ws:
            client = CDPClient(browser_ws, timeout=3.0)
            try:
                client.send("Browser.close", timeout=3.0)
            finally:
                client.close()
    except Exception:
        pass


def _find_completed_file_in_dir(dl_dir: Path, before: set[str]) -> Path | None:
    if not dl_dir.is_dir():
        return None
    partial_suffixes = (".crdownload", ".part", ".tmp", ".download")
    for entry in sorted(dl_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not entry.is_file():
            continue
        name = entry.name
        if name in before:
            continue
        if name.lower().endswith(partial_suffixes):
            continue
        try:
            if entry.stat().st_size > MIN_PDF_BYTES:
                return entry
        except OSError:
            continue
    return None


def _cdp_fetch_workflow(
    cdp: CDPClient,
    *,
    doi: str,
    start_url: str,
    temp_pdf_path: Path,
    temp_dl_dir: Path,
    challenge_shot_path: Path,
    timeout: float,
    interstitial_wait: float,
) -> dict[str, Any]:
    """Execute the full page-inspect -> 3-stage PDF fetch workflow over a CDP page client."""
    cdp.send("Page.enable", timeout=10.0)
    cdp.send("Runtime.enable", timeout=10.0)

    def arm_download_dir() -> set[str]:
        temp_dl_dir.mkdir(parents=True, exist_ok=True)
        before = {p.name for p in temp_dl_dir.iterdir() if p.is_file()}
        for method in ("Browser.setDownloadBehavior", "Page.setDownloadBehavior"):
            try:
                params: dict[str, Any] = {
                    "behavior": "allow",
                    "downloadPath": str(temp_dl_dir),
                }
                if method.startswith("Browser."):
                    params["eventsEnabled"] = True
                cdp.send(method, params, timeout=5.0)
                break
            except Exception:
                continue
        return before

    def wait_download_file(before: set[str], wait_sec: float) -> tuple[Path | None, str]:
        dl_url = ""
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            ev_begin = cdp.pop_event("Browser.downloadWillBegin")
            if ev_begin:
                dl_url = (ev_begin.get("params") or {}).get("url") or dl_url
            ev_prog = cdp.pop_event("Browser.downloadProgress")
            if ev_prog:
                state = (ev_prog.get("params") or {}).get("state")
                if state == "completed":
                    found = _find_completed_file_in_dir(temp_dl_dir, before)
                    if found:
                        return (found, dl_url)
                elif state == "canceled":
                    return (None, dl_url)
            found = _find_completed_file_in_dir(temp_dl_dir, before)
            if found:
                return (found, dl_url)
            # Briefly poll socket for any incoming CDP download event
            cdp.wait_for_event("Browser.downloadProgress", timeout=min(0.4, max(0.05, deadline - time.monotonic())))
        return (_find_completed_file_in_dir(temp_dl_dir, before), dl_url)

    def navigate(url: str, nav_timeout: float = 45.0) -> None:
        cdp.events.clear()
        res = cdp.send("Page.navigate", {"url": url}, timeout=min(nav_timeout, timeout))
        if res.get("errorText") and "ERR_ABORTED" not in str(res.get("errorText")):
            raise CDPError(f"Navigation failed: {res.get('errorText')}")
        # Wait for loadEventFired (bounded; some PDFs/redirects emit frameStoppedLoading instead)
        cdp.wait_for_event("Page.loadEventFired", timeout=min(12.0, nav_timeout))

    def inspect_page() -> dict[str, Any]:
        val = cdp.call_function(JS_INSPECT_PAGE, doi, await_promise=False, timeout=15.0)
        return val if isinstance(val, dict) else {}

    def fetch_pdf_in_page(target_url: str) -> dict[str, Any]:
        val = cdp.call_function(JS_FETCH_PDF_IN_PAGE, target_url, await_promise=True, timeout=min(45.0, timeout))
        return val if isinstance(val, dict) else {"ok": False, "isPdf": False}

    def save_b64_pdf(b64_data: str) -> int:
        raw = base64.b64decode(b64_data)
        temp_pdf_path.write_bytes(raw)
        return len(raw)

    def capture_challenge_result(info: dict[str, Any], detail: str) -> dict[str, Any]:
        shot_path: str | None = None
        png = cdp.capture_screenshot(timeout=8.0)
        if png:
            try:
                challenge_shot_path.write_bytes(png)
                shot_path = str(challenge_shot_path)
            except OSError:
                shot_path = None
        return {
            "ok": False,
            "reason": "challenge",
            "screenshot": shot_path,
            "page_title": (info.get("title") or "")[:120] or None,
            "landing_url": strip_query(info.get("url")),
            "detail": detail,
            "window_kept_open": True,
        }

    def login_result(info: dict[str, Any], detail: str) -> dict[str, Any]:
        return {
            "ok": False,
            "reason": "needs_login",
            "page_title": (info.get("title") or "")[:120] or None,
            "landing_url": strip_query(info.get("url")),
            "detail": detail,
            "window_kept_open": True,
        }

    # Wait-only interstitial loop: NEVER click, NEVER solve, NEVER inject evasion
    def wait_out_interstitial(initial_info: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        info = initial_info
        chal = detect_challenge(info)
        preparing = "preparing your download" in f"{info.get('title') or ''} {info.get('bodyText') or ''}".lower()
        if not chal and not preparing:
            return (info, None)

        deadline = time.monotonic() + min(interstitial_wait, timeout)
        while time.monotonic() < deadline:
            time.sleep(min(0.5, max(0.05, deadline - time.monotonic())))
            info = inspect_page()
            if "pdf" in (info.get("contentType") or "").lower():
                return (info, None)
            chal = detect_challenge(info)
            preparing = "preparing your download" in f"{info.get('title') or ''} {info.get('bodyText') or ''}".lower()
            if not chal and not preparing:
                return (info, None)
        return (info, detect_challenge(info))

    def try_navigate_and_fetch(nav_url: str, depth: int = 0) -> dict[str, Any] | None:
        if depth > 2:
            return None
        before_dl = arm_download_dir()
        nav_err: str | None = None
        try:
            navigate(nav_url, nav_timeout=min(45.0, timeout))
        except Exception as exc:
            nav_err = str(exc)

        # Check if navigation itself triggered a browser download (Content-Disposition: attachment)
        dl_file, dl_url = wait_download_file(before_dl, wait_sec=3.0 if nav_err else 0.3)
        if dl_file:
            shutil.copy2(dl_file, temp_pdf_path)
            return {
                "ok": True,
                "method": "download_event",
                "pdf_url": strip_query(dl_url or nav_url),
                "bytes": temp_pdf_path.stat().st_size,
            }
        if nav_err:
            return {"ok": False, "error": nav_err[:200]}

        info = inspect_page()
        info, chal = wait_out_interstitial(info)
        if chal:
            return capture_challenge_result(info, chal)
        login_detail = detect_login_page(info)
        if login_detail:
            return login_result(info, login_detail)

        refresh_url = parse_meta_refresh_url(info.get("metaRefresh"), info.get("url") or nav_url)
        if refresh_url and refresh_url != info.get("url"):
            return try_navigate_and_fetch(refresh_url, depth + 1)

        direct_res = fetch_pdf_in_page(info.get("url") or nav_url)
        if direct_res.get("ok") and direct_res.get("isPdf") and direct_res.get("b64"):
            size = save_b64_pdf(direct_res["b64"])
            return {
                "ok": True,
                "method": "navigate_fetch",
                "pdf_url": strip_query(direct_res.get("finalUrl") or info.get("url") or nav_url),
                "bytes": size,
            }

        embedded_urls: list[str] = []
        for fr in info.get("iframes") or []:
            src = fr.get("src") or ""
            abs_u = safe_abs_url(src, info.get("url") or nav_url)
            if abs_u and abs_u != info.get("url") and abs_u not in embedded_urls:
                embedded_urls.append(abs_u)
        for rev in direct_res.get("revealed") or []:
            abs_u = safe_abs_url(rev, info.get("url") or nav_url)
            if abs_u and abs_u != info.get("url") and abs_u not in embedded_urls:
                embedded_urls.append(abs_u)

        for eu in embedded_urls[:4]:
            sub_res = fetch_pdf_in_page(eu)
            if sub_res.get("ok") and sub_res.get("isPdf") and sub_res.get("b64"):
                size = save_b64_pdf(sub_res["b64"])
                return {
                    "ok": True,
                    "method": "navigate_fetch",
                    "pdf_url": strip_query(sub_res.get("finalUrl") or eu),
                    "bytes": size,
                }
            if sub_res.get("fetchError") or sub_res.get("revealed"):
                deeper = try_navigate_and_fetch(eu, depth + 1)
                if deeper and (deeper.get("ok") or deeper.get("reason") in ("challenge", "needs_login")):
                    return deeper

        return {
            "ok": False,
            "isPaywall": bool(direct_res.get("isPaywall")),
            "isLogin": bool(direct_res.get("isLogin")),
            "landingUrl": strip_query(info.get("url")),
        }

    # --- Entry: navigate to landing / DOI URL ---
    navigate(start_url, nav_timeout=min(45.0, timeout))
    info = inspect_page()
    info, chal = wait_out_interstitial(info)
    if chal:
        return capture_challenge_result(info, chal)

    # Follow legitimate resolver redirects (doi.org, linkinghub.elsevier.com, meta-refresh)
    for _ in range(3):
        if not is_legit_redirect_page(info):
            break
        next_url = parse_meta_refresh_url(info.get("metaRefresh"), info.get("url") or start_url)
        if next_url and next_url != info.get("url"):
            navigate(next_url, nav_timeout=min(45.0, timeout))
        else:
            time.sleep(0.5)
        info = inspect_page()
        info, chal = wait_out_interstitial(info)
        if chal:
            return capture_challenge_result(info, chal)

    login_detail = detect_login_page(info)
    if login_detail:
        return login_result(info, login_detail)

    not_found_detail = detect_not_found(info)
    if not_found_detail:
        return {
            "ok": False,
            "reason": "not_found",
            "landing_url": strip_query(info.get("url")),
            "detail": not_found_detail,
        }

    landing_url = info.get("url") or start_url
    access_info = analyze_access(info)

    # Stage 0: Landing URL itself is already a PDF
    if "pdf" in (info.get("contentType") or "").lower():
        self_res = fetch_pdf_in_page(landing_url)
        if self_res.get("ok") and self_res.get("isPdf") and self_res.get("b64"):
            size = save_b64_pdf(self_res["b64"])
            return {
                "ok": True,
                "method": "inpage_fetch",
                "pdf_url": strip_query(self_res.get("finalUrl") or landing_url),
                "bytes": size,
            }

    candidates = build_pdf_candidates(info, doi)
    saw_paywall = bool(access_info["hasPaywall"] and not access_info["hasPositive"])
    saw_challenge = False
    saw_login = False
    fetch_saw_challenge = False
    nav_queue: list[str] = []

    # Stage 1: Same-origin in-page fetch(url, {credentials: "include"})
    for cand in candidates:
        res = fetch_pdf_in_page(cand["url"])
        if res.get("ok") and res.get("isPdf") and res.get("b64"):
            size = save_b64_pdf(res["b64"])
            return {
                "ok": True,
                "method": "inpage_fetch",
                "pdf_url": strip_query(res.get("finalUrl") or cand["url"]),
                "bytes": size,
            }
        if res.get("isChallenge"):
            fetch_saw_challenge = True
            target = res.get("finalUrl") or cand["url"]
            if target not in nav_queue:
                nav_queue.append(target)
            continue
        if res.get("isLogin"):
            saw_login = True
            target = res.get("finalUrl") or cand["url"]
            if target not in nav_queue:
                nav_queue.append(target)
            continue
        if res.get("isPaywall"):
            saw_paywall = True
        if res.get("revealed"):
            for r in res["revealed"]:
                abs_u = safe_abs_url(r, res.get("finalUrl") or cand["url"])
                if abs_u and abs_u not in nav_queue:
                    nav_queue.append(abs_u)
        elif res.get("fetchError") or (
            res.get("ct")
            and "html" in str(res.get("ct")).lower()
            and 200 <= int(res.get("status") or 0) < 400
        ):
            target = res.get("finalUrl") or cand["url"]
            if target not in nav_queue:
                nav_queue.append(target)

    # Stage 2: Navigate to cross-host / viewer / redirect targets and fetch location.href
    for nav_target in nav_queue[:4]:
        nav_res = try_navigate_and_fetch(nav_target, depth=0)
        if not nav_res:
            continue
        if nav_res.get("ok"):
            return nav_res
        if nav_res.get("reason") == "challenge":
            return nav_res
        if nav_res.get("reason") == "needs_login":
            return nav_res
        if nav_res.get("isPaywall"):
            saw_paywall = True
        if nav_res.get("isLogin"):
            saw_login = True

    # Stage 3: Return to landing page, arm download event, click Download/View PDF control
    try:
        cur_info = inspect_page()
        if strip_query(cur_info.get("url")) != strip_query(landing_url):
            navigate(landing_url, nav_timeout=min(30.0, timeout))
        before_dl = arm_download_dir()
        clicked = cdp.call_function(JS_CLICK_DOWNLOAD_CONTROL, await_promise=False, timeout=10.0)
        if isinstance(clicked, dict) and clicked.get("clicked"):
            dl_file, dl_url = wait_download_file(before_dl, wait_sec=min(15.0, timeout))
            if dl_file:
                shutil.copy2(dl_file, temp_pdf_path)
                return {
                    "ok": True,
                    "method": "download_event",
                    "pdf_url": strip_query(dl_url or clicked.get("href") or landing_url),
                    "bytes": temp_pdf_path.stat().st_size,
                }
    except Exception:
        pass

    if saw_challenge or fetch_saw_challenge:
        return capture_challenge_result(info, "pdf_endpoint_challenge")
    if saw_login:
        return login_result(info, "pdf_endpoint_login")
    if saw_paywall or (access_info["hasPaywall"] and not access_info["hasPositive"]):
        return {
            "ok": False,
            "reason": "no_entitlement",
            "access_text": access_info["accessText"]
            or "Paywall detected; institutional access is not active.",
            "landing_url": strip_query(landing_url),
        }
    return {
        "ok": False,
        "reason": "not_found",
        "detail": "no_pdf_link" if not candidates else "pdf_fetch_failed",
        "access_text": access_info["accessText"] or None,
        "landing_url": strip_query(landing_url),
        "candidates_tried": [strip_query(c["url"]) for c in candidates],
    }


def run_chromium_driver(
    *,
    driver_name: str,
    browser_exe: str | None,
    profile_dir: Path,
    cdp_url: str | None,
    doi: str,
    start_url: str,
    temp_pdf_path: Path,
    temp_dl_dir: Path,
    challenge_shot_path: Path,
    timeout: float,
    interstitial_wait: float,
) -> dict[str, Any]:
    launched_proc: subprocess.Popen[Any] | None = None
    cdp_http_base: str | None = None
    created_target_id: str | None = None
    ws_url: str | None = None
    res: dict[str, Any] | None = None

    try:
        if cdp_url:
            if cdp_url.startswith("ws://"):
                ws_url = cdp_url
            else:
                cdp_http_base = cdp_url.rstrip("/")
                ws_url, created_target_id = _create_cdp_page_target(cdp_http_base)
        else:
            if not browser_exe or not os.path.isfile(browser_exe):
                return {
                    "ok": False,
                    "reason": "error",
                    "driver": driver_name,
                    "detail": f"Browser executable not found for driver '{driver_name}'.",
                }
            port, launched_proc = launch_dedicated_chromium(
                browser_exe,
                profile_dir,
                start_url="about:blank",
                reuse_existing=True,
                wait_ready_seconds=min(15.0, timeout),
            )
            cdp_http_base = f"http://127.0.0.1:{port}"
            ws_url, created_target_id = _create_cdp_page_target(cdp_http_base)

        client = CDPClient(ws_url, timeout=min(15.0, timeout))
        try:
            res = _cdp_fetch_workflow(
                client,
                doi=doi,
                start_url=start_url,
                temp_pdf_path=temp_pdf_path,
                temp_dl_dir=temp_dl_dir,
                challenge_shot_path=challenge_shot_path,
                timeout=timeout,
                interstitial_wait=interstitial_wait,
            )
            res["driver"] = driver_name
            return res
        finally:
            client.close()
    except Exception as exc:
        return {
            "ok": False,
            "reason": "error",
            "driver": driver_name,
            "error": str(exc)[:400],
        }
    finally:
        # Leave tab & window open when human action is required (challenge or needs_login)
        keep_open = isinstance(res, dict) and res.get("reason") in ("challenge", "needs_login")
        if not keep_open:
            if cdp_http_base and created_target_id:
                _close_cdp_target(cdp_http_base, created_target_id)
            if launched_proc is not None and cdp_http_base:
                _close_cdp_browser(cdp_http_base)


# ---------------------------------------------------------------------------
# Ego Lite driver (generalized from ego_fetch_pdf.py, zero CAPTCHA clicks)
# ---------------------------------------------------------------------------


def build_ego_mjs_script(config: dict[str, Any]) -> str:
    """Generate the ephemeral Node ESM script executed by `ego-browser nodejs`."""
    config_json = json.dumps(config, ensure_ascii=False)
    return f"""// Auto-generated ephemeral ego-browser PDF fetch script (wait-only on challenges).
const CFG = {config_json};

const {{ writeFile, stat }} = await import("node:fs/promises");

function stripQuery(u) {{
  if (!u || typeof u !== "string") return "";
  return u.split("?")[0].split("#")[0];
}}

function safeAbsUrl(raw, base) {{
  if (!raw || typeof raw !== "string") return null;
  try {{
    const u = new URL(raw.trim(), base);
    if (u.protocol === "http:" || u.protocol === "https:") return u.href;
  }} catch {{}}
  return null;
}}

async function inspectPage(page) {{
  return await page.evaluate({JS_INSPECT_PAGE}, CFG.doi);
}}

function detectChallenge(info) {{
  const title = (info.title || "").trim();
  const body = (info.bodyText || "").trim();
  if (info.hasCraftPdfChallenge) return "elsevier:craft_pdf_challenge";
  if (/just a moment|verify you are human|checking your browser|attention required|human verification|are you a robot|security check|ddos-guard|bot protection|please wait\\.\\.\\./i.test(title)) {{
    return `title:${{title.slice(0, 80)}}`;
  }}
  if (body.length < 3000 && /verify you are human|checking your browser before accessing|just a moment\\.\\.\\.|performing security verification|enable javascript and cookies to continue|please stand by, while we are checking your browser|why do i have to complete a captcha|confirm you are human|verify that you are not a robot/i.test(body)) {{
    return "body:challenge_interstitial";
  }}
  if (info.hasChallengeWidget && body.length < 2500) {{
    if (/captcha|cloudflare|turnstile|human|robot|verify|security|blocked|challenge/i.test(body) || body.length < 400) {{
      return "widget:challenge_detected";
    }}
  }}
  return null;
}}

function detectLoginPage(info) {{
  const host = (info.hostname || "").toLowerCase();
  const path = (info.pathname || "").toLowerCase();
  const title = (info.title || "").trim();
  const body = (info.bodyText || "").trim();
  if (/(^|\\.)(idp\\.|sso\\.|login\\.microsoftonline\\.com|accounts\\.google\\.com|okta\\.com|openathens\\.net|wayf\\.|seamlessaccess\\.org|id\\.elsevier\\.com|iam\\.atypon\\.com)/.test(host)) {{
    return `sso_host:${{host}}`;
  }}
  if (/\\/(shibboleth|idp\\/|sso\\/|saml|cas\\/login|ezproxy|openathens|wayf|oauth2?\\/authorize|action\\/ssostart|login\\b|signin\\b|sign-in\\b)/.test(path) && !info.citationPdf) {{
    return `sso_path:${{path.slice(0, 80)}}`;
  }}
  if (info.hasPasswordInput && !info.citationPdf && /sign in|log in|login|password|single sign-on|shibboleth|openathens|ezproxy|institutional|two-factor|2fa|mfa|로그인|인증/i.test(`${{title}}\\n${{body.slice(0, 2000)}}`)) {{
    return "form:password_login";
  }}
  if (!info.citationPdf && body.length < 2500 && /enter your institutional|select your institution|single sign-on|two-factor authentication|enter verification code|openathens login|shibboleth identity provider|ezproxy login/i.test(`${{title}}\\n${{body}}`)) {{
    return "page:sso_or_mfa";
  }}
  return null;
}}

function analyzeAccess(info) {{
  const inst = (info.institutionLabels || []).join(" | ");
  const text = `${{info.title || ""}}\\n${{inst}}\\n${{info.bodyText || ""}}`;
  const positiveMatches = (
    text.match(/(Access provided by[^\\n]{{0,80}}|Access through[^\\n]{{0,80}}|Brought to you by[^\\n]{{0,80}}|You have full text access[^\\n]{{0,60}}|You have access[^\\n]{{0,60}}|Full text access|Full Access|Free Access|Open Access|Institutional Access)/gi) || []
  ).map((s) => s.trim());
  const paywallMatches = (
    text.match(/(Get Access|Purchase PDF|Purchase this article|Purchase access|Buy this article|Buy article|Rent this article|Purchase Instant Access|Access through your institution|Log in via an institution|Sign in to view full text|Subscribe to journal|Get full text access|Institutional Login)/gi) || []
  ).map((s) => s.trim());
  const hasPositive = positiveMatches.some((m) =>
    /access provided by|brought to you by|you have full text access|you have access|full text access|full access|free access|open access/i.test(m)
  );
  const hasPaywall = paywallMatches.some((m) =>
    /get access|purchase|buy this article|buy article|rent this article|access through your institution|log in via an institution|sign in to view full text|subscribe to journal/i.test(m)
  );
  return {{
    hasPositive,
    hasPaywall,
    accessText: [...new Set([...positiveMatches, ...paywallMatches])].slice(0, 8).join(" | "),
  }};
}}

function parseMetaRefreshUrl(metaRefresh, baseUrl) {{
  if (!metaRefresh) return null;
  const m = metaRefresh.match(/url\\s*=\\s*['"]?([^'";\\s]+)['"]?/i);
  return m ? safeAbsUrl(m[1], baseUrl) : null;
}}

function isLegitRedirectPage(info) {{
  const host = (info.hostname || "").toLowerCase();
  const title = (info.title || "").trim().toLowerCase();
  const bodyLen = (info.bodyText || "").trim().length;
  if (parseMetaRefreshUrl(info.metaRefresh, info.url)) return true;
  if (host === "doi.org" || host === "dx.doi.org" || host === "linkinghub.elsevier.com") return true;
  if ((title === "redirecting" || title === "redirecting..." || title === "") && bodyLen < 250 && !info.contentType.includes("pdf")) return true;
  return false;
}}

async function captureChallengeAndReturn(page, landingUrl, detail, spaceId) {{
  let shotPath = null;
  try {{
    const png = await page.screenshot();
    await writeFile(CFG.challengeShotPath, png);
    shotPath = CFG.challengeShotPath;
  }} catch {{}}
  let pageTitle = null;
  try {{
    pageTitle = await page.evaluate(() => (document.title || "").slice(0, 120));
  }} catch {{}}
  return {{
    ok: false,
    reason: "challenge",
    screenshot: shotPath,
    page_title: pageTitle,
    landing_url: stripQuery(landingUrl),
    detail,
    task_space_id: spaceId,
    window_kept_open: true,
  }};
}}

function buildPdfCandidates(info, doi) {{
  const candidates = [];
  const seen = new Set();
  const base = info.url;
  const origin = info.origin;
  const host = (info.hostname || "").toLowerCase();
  const path = info.pathname || "";
  function add(rawUrl, source, priority) {{
    const abs = safeAbsUrl(rawUrl, base);
    if (!abs || seen.has(abs)) return;
    seen.add(abs);
    candidates.push({{ url: abs, source, priority }});
  }}
  if (info.citationPdf) add(info.citationPdf, "meta_citation_pdf_url", 10);
  if (/ascelibrary\\.org|tandfonline\\.com|sagepub\\.com|pubs\\.acs\\.org|epubs\\.siam\\.org|liebertpub\\.com|annualreviews\\.org|dl\\.acm\\.org/i.test(host) || /\\/doi\\/(abs|full|epdf)?\\//i.test(path)) {{
    for (const a of info.anchors) {{
      if (/\\/doi\\/pdf\\//i.test(a.href)) add(a.href, "publisher_atypon_anchor", 20);
      if (/\\/doi\\/epdf\\//i.test(a.href)) add(a.href.replace(/\\/doi\\/epdf\\//i, "/doi/pdf/"), "publisher_epdf_to_pdf", 21);
    }}
    if (doi && /ascelibrary\\.org|tandfonline\\.com|sagepub\\.com|dl\\.acm\\.org/i.test(host)) {{
      add(`${{origin}}/doi/pdf/${{doi}}?download=true`, "publisher_atypon_doi_dl", 22);
      add(`${{origin}}/doi/pdf/${{doi}}`, "publisher_atypon_doi", 23);
    }}
  }}
  if (/onlinelibrary\\.wiley\\.com/i.test(host)) {{
    for (const a of info.anchors) {{
      if (/\\/doi\\/pdfdirect\\//i.test(a.href)) add(a.href, "publisher_wiley_anchor", 20);
      if (/\\/doi\\/epdf\\//i.test(a.href)) add(a.href.replace(/\\/doi\\/epdf\\//i, "/doi/pdfdirect/"), "publisher_wiley_epdf", 21);
    }}
    if (doi) {{
      add(`${{origin}}/doi/pdfdirect/${{doi}}?download=true`, "publisher_wiley_pdfdirect_dl", 22);
      add(`${{origin}}/doi/pdfdirect/${{doi}}`, "publisher_wiley_pdfdirect", 23);
      add(`${{origin}}/doi/pdf/${{doi}}`, "publisher_wiley_pdf", 24);
    }}
  }}
  if (/link\\.springer\\.com|springeropen\\.com|biomedcentral\\.com/i.test(host)) {{
    for (const a of info.anchors) if (/\\/content\\/pdf\\//i.test(a.href)) add(a.href, "publisher_springer_anchor", 20);
    if (doi) add(`${{origin}}/content/pdf/${{doi}}.pdf`, "publisher_springer_pattern", 22);
  }}
  if (/nature\\.com/i.test(host)) {{
    for (const a of info.anchors) if (/\\/articles\\/[^/]+\\.pdf/i.test(a.href)) add(a.href, "publisher_nature_anchor", 20);
    const nm = path.match(/\\/articles\\/([^/?#]+)/i);
    if (nm) add(`${{origin}}/articles/${{nm[1]}}.pdf`, "publisher_nature_pattern", 22);
  }}
  if (/sciencedirect\\.com/i.test(host)) {{
    for (const u of info.sdPdfUrls || []) add(u, "publisher_sd_json", 19);
    for (const a of info.anchors) {{
      const combo = `${{a.text}} ${{a.aria}}`;
      if (/pdfft/i.test(a.href) || /pdf\\.sciencedirectassets\\.com/i.test(a.href)) add(a.href, "publisher_sd_pdfft", 20);
      else if (/^(view|download)\\s+pdf$/i.test(a.text) || /(view|download)\\s+pdf/i.test(combo)) add(a.href, "publisher_sd_link", 21);
    }}
    const piiM = path.match(/\\/pii\\/([A-Z0-9]+)/i);
    if (piiM) add(`${{origin}}/science/article/pii/${{piiM[1]}}/pdfft?isDTMRedir=true&download=true`, "publisher_sd_pii_pdfft", 25);
  }}
  if (/ieeexplore\\.ieee\\.org/i.test(host)) {{
    for (const a of info.anchors) if (/\\/stamp\\/stamp\\.jsp|stampPDF\\/getPDF\\.jsp/i.test(a.href)) add(a.href, "publisher_ieee_stamp", 20);
    const docM = path.match(/\\/document\\/(\\d+)/i);
    if (docM) add(`${{origin}}/stamp/stamp.jsp?tp=&arnumber=${{docM[1]}}`, "publisher_ieee_pattern", 22);
  }}
  if (/mdpi\\.com|frontiersin\\.org|plos\\.org|arxiv\\.org/i.test(host)) {{
    for (const a of info.anchors) if (/\\.pdf(\\?|$)|\\/pdf(\\/|\\?|$)|type=printable/i.test(a.href)) add(a.href, "publisher_oa_direct", 20);
    if (/mdpi\\.com/i.test(host) && !/\\/pdf\\b/i.test(path)) add(`${{origin}}${{path.replace(/\\/$/, "")}}/pdf`, "publisher_mdpi_pattern", 23);
  }}
  const badRe = /supplementary|supplement|appendix|guideline|instruction|privacy|terms|cookie|help|faq|adobe|acrobat|citation|bibtex|ris|export|permissions|reprints|erratum|corrigendum/i;
  for (const a of info.anchors) {{
    if (!a.href) continue;
    let ah;
    try {{ ah = new URL(a.href); }} catch {{ continue; }}
    const sameRoot = ah.hostname === host || ah.hostname.endsWith("." + host.replace(/^www\\./, "")) || host.endsWith("." + ah.hostname.replace(/^www\\./, "")) || /sciencedirectassets\\.com/i.test(ah.hostname);
    if (!sameRoot) continue;
    const label = `${{a.text}} ${{a.aria}}`.trim();
    if (badRe.test(label) || badRe.test(ah.pathname)) continue;
    if (/pdf/i.test(ah.pathname + ah.search) || /\\bpdf\\b/i.test(label)) {{
      const href = /\\/epdf\\//i.test(a.href) ? a.href.replace(/\\/epdf\\//i, "/pdf/") : a.href;
      add(href, "fallback_anchor", 40);
    }}
  }}
  candidates.sort((a, b) => a.priority - b.priority);
  return candidates.slice(0, 10);
}}

async function fetchPdfInPage(page, targetUrl) {{
  return await page.evaluate({JS_FETCH_PDF_IN_PAGE}, targetUrl);
}}

async function saveBase64Pdf(b64) {{
  const raw = Buffer.from(b64, "base64");
  await writeFile(CFG.tempPdfPath, raw);
  return raw.length;
}}

async function waitOutInterstitial(page) {{
  try {{
    await page.waitForFunction(() => {{
      if (document.contentType === "application/pdf") return true;
      const t = (document.title || "") + " " + ((document.body && document.body.innerText) || "").slice(0, 3000);
      return !/just a moment|verify you are human|checking your browser|preparing your download|attention required/i.test(t);
    }}, undefined, {{ timeout: CFG.interstitialWaitMs || 30000 }});
  }} catch {{}}
  const info = await inspectPage(page);
  return {{ info, chal: detectChallenge(info) }};
}}

async function tryNavigateAndFetch(page, navUrl, spaceId, depth = 0) {{
  if (depth > 2) return null;
  let dlPromise = null;
  let gotoErr = null;
  try {{
    dlPromise = page.waitForEvent("download", {{ timeout: 12000 }}).catch(() => null);
    await page.goto(navUrl, {{ timeout: 45000 }});
  }} catch (e) {{
    gotoErr = String(e);
  }}
  if (gotoErr) {{
    const dl = dlPromise ? await dlPromise : null;
    if (dl) {{
      await dl.saveAs(CFG.tempPdfPath);
      const st = await stat(CFG.tempPdfPath);
      if (st.size > 1000) {{
        return {{ ok: true, method: "download_event", pdf_url: stripQuery(dl.url() || navUrl), bytes: st.size }};
      }}
    }}
    return {{ ok: false, error: gotoErr.slice(0, 200) }};
  }}
  try {{ await page.waitForLoadState("load", {{ timeout: 10000 }}); }} catch {{}}
  let info = await inspectPage(page);
  let chal = detectChallenge(info);
  if (chal) {{
    ({{ info, chal }} = await waitOutInterstitial(page));
    if (chal) return await captureChallengeAndReturn(page, info.url, chal, spaceId);
  }}
  const loginDetail = detectLoginPage(info);
  if (loginDetail) {{
    return {{ ok: false, reason: "needs_login", page_title: (info.title || "").slice(0, 120), landing_url: stripQuery(info.url), detail: loginDetail, task_space_id: spaceId, window_kept_open: true }};
  }}
  const refreshUrl = parseMetaRefreshUrl(info.metaRefresh, info.url);
  if (refreshUrl && refreshUrl !== info.url) {{
    return await tryNavigateAndFetch(page, refreshUrl, spaceId, depth + 1);
  }}
  const directRes = await fetchPdfInPage(page, info.url);
  if (directRes.ok && directRes.isPdf && directRes.b64) {{
    const bytes = await saveBase64Pdf(directRes.b64);
    return {{ ok: true, method: "navigate_fetch", pdf_url: stripQuery(directRes.finalUrl || info.url), bytes }};
  }}
  const embeddedUrls = [];
  for (const fr of info.iframes || []) {{
    const abs = safeAbsUrl(fr.src, info.url);
    if (abs && abs !== info.url) embeddedUrls.push(abs);
  }}
  for (const r of directRes.revealed || []) {{
    const abs = safeAbsUrl(r, info.url);
    if (abs && abs !== info.url) embeddedUrls.push(abs);
  }}
  for (const eu of [...new Set(embeddedUrls)].slice(0, 4)) {{
    const subRes = await fetchPdfInPage(page, eu);
    if (subRes.ok && subRes.isPdf && subRes.b64) {{
      const bytes = await saveBase64Pdf(subRes.b64);
      return {{ ok: true, method: "navigate_fetch", pdf_url: stripQuery(subRes.finalUrl || eu), bytes }};
    }}
    if (subRes.fetchError || (subRes.revealed && subRes.revealed.length)) {{
      const deeper = await tryNavigateAndFetch(page, eu, spaceId, depth + 1);
      if (deeper && (deeper.ok || deeper.reason === "challenge" || deeper.reason === "needs_login")) return deeper;
    }}
  }}
  return {{ ok: false, isPaywall: Boolean(directRes.isPaywall), isLogin: Boolean(directRes.isLogin), landingUrl: stripQuery(info.url) }};
}}

let task = null;
let result = {{ ok: false, reason: "error", detail: "unknown_error" }};

try {{
  const spaceName = `Fetch PDF ${{CFG.doi || "url"}} [${{CFG.runId}}]`;
  task = await taskSpace(spaceName);
  const page = task.page("p1");
  await page.goto(CFG.startUrl, {{ timeout: 45000 }});
  try {{ await page.waitForLoadState("load", {{ timeout: 15000 }}); }} catch {{}}

  let info = await inspectPage(page);
  let chal = detectChallenge(info);
  if (chal) ({{ info, chal }} = await waitOutInterstitial(page));

  if (chal) {{
    result = await captureChallengeAndReturn(page, info.url, chal, task.spaceId);
  }} else {{
    for (let hop = 0; hop < 3 && isLegitRedirectPage(info); hop++) {{
      const nextUrl = parseMetaRefreshUrl(info.metaRefresh, info.url);
      if (nextUrl && nextUrl !== info.url) {{
        await page.goto(nextUrl, {{ timeout: 45000 }});
      }} else {{
        const prevHost = info.hostname;
        try {{
          await page.waitForFunction((h) => location.hostname !== h || (document.body?.innerText || "").trim().length > 300, prevHost, {{ timeout: 10000 }});
        }} catch {{}}
      }}
      try {{ await page.waitForLoadState("load", {{ timeout: 10000 }}); }} catch {{}}
      info = await inspectPage(page);
      chal = detectChallenge(info);
      if (chal) ({{ info, chal }} = await waitOutInterstitial(page));
      if (chal) {{
        result = await captureChallengeAndReturn(page, info.url, chal, task.spaceId);
        break;
      }}
    }}

    if (!chal) {{
      const loginDetail = detectLoginPage(info);
      if (loginDetail) {{
        result = {{ ok: false, reason: "needs_login", page_title: (info.title || "").slice(0, 120), landing_url: stripQuery(info.url), detail: loginDetail, task_space_id: task.spaceId, window_kept_open: true }};
      }} else {{
        const landingUrl = info.url;
        const accessInfo = analyzeAccess(info);
        if ((info.contentType || "").toLowerCase().includes("pdf")) {{
          const selfRes = await fetchPdfInPage(page, info.url);
          if (selfRes.ok && selfRes.isPdf && selfRes.b64) {{
            const bytes = await saveBase64Pdf(selfRes.b64);
            result = {{ ok: true, method: "inpage_fetch", pdf_url: stripQuery(selfRes.finalUrl || info.url), bytes }};
          }}
        }}
        if (!result.ok) {{
          const candidates = buildPdfCandidates(info, CFG.doi || "");
          let sawPaywall = accessInfo.hasPaywall && !accessInfo.hasPositive;
          let sawChallenge = false;
          let sawLogin = false;
          const navQueue = [];
          for (const cand of candidates) {{
            const res = await fetchPdfInPage(page, cand.url);
            if (res.ok && res.isPdf && res.b64) {{
              const bytes = await saveBase64Pdf(res.b64);
              result = {{ ok: true, method: "inpage_fetch", pdf_url: stripQuery(res.finalUrl || cand.url), bytes }};
              break;
            }}
            if (res.isChallenge) {{ sawChallenge = true; navQueue.push(res.finalUrl || cand.url); continue; }}
            if (res.isLogin) {{ sawLogin = true; navQueue.push(res.finalUrl || cand.url); continue; }}
            if (res.isPaywall) sawPaywall = true;
            if (res.revealed && res.revealed.length) {{
              for (const r of res.revealed) {{
                const abs = safeAbsUrl(r, res.finalUrl || cand.url);
                if (abs) navQueue.push(abs);
              }}
            }} else if (res.fetchError || (res.ct && /html/i.test(res.ct) && res.status >= 200 && res.status < 400)) {{
              navQueue.push(res.finalUrl || cand.url);
            }}
          }}
          if (!result.ok && navQueue.length > 0) {{
            for (const navTarget of [...new Set(navQueue)].slice(0, 4)) {{
              const navRes = await tryNavigateAndFetch(page, navTarget, task.spaceId, 0);
              if (navRes && navRes.ok) {{ result = navRes; break; }}
              if (navRes && (navRes.reason === "challenge" || navRes.reason === "needs_login")) {{ result = navRes; break; }}
              if (navRes && navRes.isPaywall) sawPaywall = true;
              if (navRes && navRes.isLogin) sawLogin = true;
            }}
          }}
          if (!result.ok && result.reason !== "challenge" && result.reason !== "needs_login") {{
            if (sawChallenge) result = await captureChallengeAndReturn(page, landingUrl, "pdf_endpoint_challenge", task.spaceId);
            else if (sawLogin) result = {{ ok: false, reason: "needs_login", page_title: (info.title || "").slice(0, 120), landing_url: stripQuery(landingUrl), detail: "pdf_endpoint_login", task_space_id: task.spaceId, window_kept_open: true }};
            else if (sawPaywall || (accessInfo.hasPaywall && !accessInfo.hasPositive)) result = {{ ok: false, reason: "no_entitlement", access_text: accessInfo.accessText || "Paywall detected; institutional access is not active.", landing_url: stripQuery(landingUrl) }};
            else result = {{ ok: false, reason: "not_found", detail: candidates.length === 0 ? "no_pdf_link" : "pdf_fetch_failed", landing_url: stripQuery(landingUrl), candidates_tried: candidates.map((c) => stripQuery(c.url)) }};
          }}
        }}
      }}
    }}
  }}
}} catch (err) {{
  result = {{ ok: false, reason: "error", error: String(err).slice(0, 400) }};
}} finally {{
  if (task) {{
    if (result.reason === "challenge" || result.reason === "needs_login") {{
      try {{ await task.handOff(); }} catch {{}}
    }} else {{
      try {{ await task.finish({{ keep: [] }}); }} catch {{}}
    }}
  }}
}}

console.log(JSON.stringify(result));
"""


def parse_last_json_line(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = ANSI_RE.sub("", text)
    for line in reversed(cleaned.splitlines()):
        s = line.strip()
        if not s.startswith("{"):
            idx = s.find("{")
            if idx == -1:
                continue
            s = s[idx:]
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    return None


def run_ego_driver(
    *,
    ego_bin: str | None,
    doi: str,
    start_url: str,
    temp_dir: Path,
    temp_pdf_path: Path,
    challenge_shot_path: Path,
    timeout: float,
    interstitial_wait: float,
) -> dict[str, Any]:
    if not ego_bin:
        return {
            "ok": False,
            "reason": "error",
            "driver": "ego",
            "detail": "ego-browser CLI not found on PATH.",
        }

    run_id = uuid.uuid4().hex[:8]
    mjs_path = temp_dir / "fetch_pdf.mjs"
    cfg = {
        "doi": doi,
        "startUrl": start_url,
        "runId": run_id,
        "tempPdfPath": str(temp_pdf_path).replace("\\", "/"),
        "challengeShotPath": str(challenge_shot_path).replace("\\", "/"),
        "interstitialWaitMs": int(interstitial_wait * 1000),
    }
    mjs_path.write_text(build_ego_mjs_script(cfg), encoding="utf-8", newline="\n")
    mjs_uri = mjs_path.resolve().as_uri()
    eval_expr = f"await import('{mjs_uri}')"

    try:
        proc = subprocess.run(
            [ego_bin, "nodejs", "-e", eval_expr],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(60, int(timeout) + 30),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "error", "driver": "ego", "detail": "timeout"}

    mjs_res = parse_last_json_line(proc.stdout) or parse_last_json_line(proc.stderr)
    if mjs_res is None:
        return {
            "ok": False,
            "reason": "error",
            "driver": "ego",
            "detail": (proc.stderr or proc.stdout or "").strip()[-400:] or "no_json_output",
        }
    mjs_res["driver"] = "ego"
    return mjs_res


# ---------------------------------------------------------------------------
# Downloads-folder fallback driver (works with ANY browser)
# ---------------------------------------------------------------------------


def _snapshot_pdfs(downloads_dir: Path) -> dict[Path, tuple[int, int]]:
    snap: dict[Path, tuple[int, int]] = {}
    if not downloads_dir.is_dir():
        return snap
    for entry in downloads_dir.iterdir():
        if entry.is_file() and entry.suffix.lower() == ".pdf":
            try:
                st = entry.stat()
                snap[entry] = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue
    return snap


def run_downloads_driver(
    *,
    downloads_dir: Path,
    start_url: str,
    doi: str | None,
    title: str | None,
    out_path: Path,
    timeout: float,
    poll_interval: float = 0.5,
    open_browser: bool = True,
) -> dict[str, Any]:
    """Open target URL in default browser and watch Downloads for a new verified PDF."""
    if not downloads_dir.is_dir():
        return {
            "ok": False,
            "reason": "error",
            "driver": "downloads",
            "detail": f"Downloads directory does not exist: {downloads_dir}",
        }

    before = _snapshot_pdfs(downloads_dir)
    if open_browser:
        try:
            webbrowser.open(start_url)
        except Exception as exc:
            return {
                "ok": False,
                "reason": "error",
                "driver": "downloads",
                "detail": f"Could not open default browser: {exc}",
            }
        sys.stderr.write(
            f"[downloads] Opened {strip_query(start_url)} in default browser. "
            f"Save the PDF to {downloads_dir} (waiting up to {int(timeout)}s)...\n"
        )
        sys.stderr.flush()

    deadline = time.monotonic() + timeout
    seen_sizes: dict[Path, int] = {}
    rejected_files: set[Path] = set()
    last_verify_fail: dict[str, Any] | None = None

    while time.monotonic() < deadline:
        current = _snapshot_pdfs(downloads_dir)
        for path, (size, mtime_ns) in sorted(
            current.items(), key=lambda kv: kv[1][1], reverse=True
        ):
            if path in rejected_files:
                continue
            prev = before.get(path)
            if prev is not None and prev == (size, mtime_ns):
                continue
            if size < MIN_PDF_BYTES:
                continue

            # Ensure file size is stable across two consecutive polls (finished writing)
            prev_seen = seen_sizes.get(path)
            if prev_seen is None or prev_seen != size:
                seen_sizes[path] = size
                continue

            # Candidate stabilized: verify in-place before moving
            v_res = verify_pdf_mod.verify_pdf(str(path), doi, title)
            if v_res.get("ok"):
                if out_path.exists():
                    return {
                        "ok": False,
                        "reason": "exists",
                        "driver": "downloads",
                        "path": str(out_path),
                    }
                out_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(out_path))
                return {
                    "ok": True,
                    "reason": "ok",
                    "driver": "downloads",
                    "path": str(out_path),
                    "bytes": out_path.stat().st_size,
                    "pages": v_res.get("pages", 0),
                    "pdf_url": strip_query(start_url),
                    "method": "downloads_fallback",
                }
            else:
                rejected_files.add(path)
                last_verify_fail = v_res

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(poll_interval, remaining))

    if last_verify_fail is not None:
        return {
            "ok": False,
            "reason": "verify_failed",
            "driver": "downloads",
            "landing_url": strip_query(start_url),
            "verify": last_verify_fail,
        }

    return {
        "ok": False,
        "reason": "not_found",
        "driver": "downloads",
        "detail": f"No matching new PDF appeared in {downloads_dir} within {timeout:g}s.",
        "landing_url": strip_query(start_url),
    }


# ---------------------------------------------------------------------------
# Subcommands: detect, login, fetch
# ---------------------------------------------------------------------------


def cmd_detect(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="browser_fetch_pdf.py detect",
        description="Detect default/installed browsers and recommended driver.",
    )
    parser.parse_args(argv)
    info = detect_browsers()
    emit({"ok": True, "reason": "ok", **info})
    return 0


def cmd_login(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="browser_fetch_pdf.py login",
        description="Open the dedicated Chromium profile window so the user can sign in once.",
    )
    parser.add_argument(
        "--driver",
        choices=("auto", "chrome", "edge", "chromium"),
        default="auto",
        help="Chromium browser driver to launch (default: auto).",
    )
    parser.add_argument(
        "--profile-dir",
        default=None,
        help="Dedicated browser profile directory (default: <skill data dir>/browser-profile).",
    )
    parser.add_argument(
        "--browser-path",
        default=None,
        help="Explicit path to a Chromium browser executable.",
    )
    parser.add_argument(
        "--url",
        default="https://scholar.google.com/",
        help="Initial URL to open in the login window (e.g., library proxy or publisher login URL).",
    )
    args = parser.parse_args(argv)

    driver, browser_exe, info = resolve_driver(args.driver, args.browser_path)
    if driver not in ("chrome", "edge", "chromium") or not browser_exe:
        emit(
            {
                "ok": False,
                "reason": "error",
                "driver": driver,
                "detail": "No Chromium browser (Chrome/Edge/Brave/Whale/Vivaldi) found for dedicated login profile.",
                "installed": info["installed"],
            }
        )
        return 1

    profile_dir = Path(args.profile_dir).expanduser() if args.profile_dir else default_profile_dir()
    try:
        port, _ = launch_dedicated_chromium(
            browser_exe,
            profile_dir,
            start_url=args.url,
            reuse_existing=True,
            wait_ready_seconds=15.0,
        )
    except Exception as exc:
        emit(
            {
                "ok": False,
                "reason": "error",
                "driver": driver,
                "error": str(exc)[:400],
            }
        )
        return 1

    emit(
        {
            "ok": True,
            "reason": "ok",
            "action": "login_window_opened",
            "driver": driver,
            "browser_path": browser_exe,
            "profile_dir": str(profile_dir.resolve(strict=False)),
            "cdp_port": port,
            "url": strip_query(args.url),
        }
    )
    return 0


def cmd_fetch(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="browser_fetch_pdf.py",
        description="Fetch a paper PDF via the user's browser and verify it.",
    )
    parser.add_argument("--doi", default=None, help="Target paper DOI.")
    parser.add_argument("--url", default=None, help="Target landing page or PDF URL.")
    parser.add_argument("--title", default=None, help="Paper title for PDF verification (recommended, especially for Elsevier).")
    parser.add_argument("--out", required=True, help="Absolute destination .pdf file path.")
    parser.add_argument(
        "--driver",
        choices=("auto", "chrome", "edge", "chromium", "ego", "downloads"),
        default="auto",
        help="Browser driver to use (default: auto, Chrome-first).",
    )
    parser.add_argument(
        "--profile-dir",
        default=None,
        help="Dedicated Chromium profile directory (default: <skill data dir>/browser-profile).",
    )
    parser.add_argument(
        "--browser-path",
        default=None,
        help="Explicit path to a Chromium browser executable.",
    )
    parser.add_argument(
        "--cdp-url",
        default=None,
        help="Connect directly to an existing loopback CDP HTTP or ws:// endpoint (for attaching or testing).",
    )
    parser.add_argument(
        "--downloads-dir",
        default=None,
        help="Downloads folder to watch when --driver downloads is used (default: ~/Downloads).",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="In downloads mode, do not automatically open the URL in the default browser.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Overall timeout in seconds (default: 120 for browser drivers, 180 for downloads).",
    )
    parser.add_argument(
        "--interstitial-wait",
        type=float,
        default=DEFAULT_INTERSTITIAL_WAIT,
        help="Max seconds to wait passively on an interstitial/challenge page (default: 30).",
    )
    args = parser.parse_args(argv)

    doi = clean_doi(args.doi)
    if args.doi and not doi:
        emit({"ok": False, "reason": "error", "detail": "invalid_doi"})
        return 1
    if not doi and not args.url:
        emit({"ok": False, "reason": "error", "detail": "Provide --doi or --url."})
        return 1

    out_path = Path(args.out).expanduser().resolve(strict=False)
    if out_path.exists():
        emit({"ok": False, "reason": "exists", "path": str(out_path)})
        return 1

    if args.url:
        start_url = args.url.strip()
    else:
        assert doi is not None
        encoded_doi = "/".join(urllib.parse.quote(seg, safe="") for seg in doi.split("/"))
        start_url = f"https://doi.org/{encoded_doi}"

    if args.cdp_url:
        driver_name = args.driver if args.driver in ("chrome", "edge", "chromium") else "chromium"
        browser_exe = args.browser_path
    else:
        driver_name, browser_exe, _ = resolve_driver(args.driver, args.browser_path)

    timeout = (
        float(args.timeout)
        if args.timeout is not None
        else (DEFAULT_DOWNLOADS_TIMEOUT if driver_name == "downloads" else DEFAULT_FETCH_TIMEOUT)
    )

    # Downloads fallback handles its own verify + move
    if driver_name == "downloads":
        dl_dir = Path(args.downloads_dir).expanduser() if args.downloads_dir else default_downloads_dir()
        res = run_downloads_driver(
            downloads_dir=dl_dir,
            start_url=start_url,
            doi=doi,
            title=args.title,
            out_path=out_path,
            timeout=timeout,
            open_browser=not args.no_open,
        )
        emit(res)
        return 0 if res.get("ok") else 1

    run_id = uuid.uuid4().hex[:8]
    temp_dir = Path(tempfile.mkdtemp(prefix=f"paper_fetch_{run_id}_"))
    token = sanitize_filename_token(doi or "paper")
    challenge_shot_path = Path(tempfile.gettempdir()) / f"paper_challenge_{token}_{int(time.time())}_{run_id}.png"

    try:
        temp_pdf_path = temp_dir / "downloaded.pdf"
        temp_dl_dir = temp_dir / "dl"

        if driver_name == "ego":
            raw_res = run_ego_driver(
                ego_bin=browser_exe,
                doi=doi or "",
                start_url=start_url,
                temp_dir=temp_dir,
                temp_pdf_path=temp_pdf_path,
                challenge_shot_path=challenge_shot_path,
                timeout=timeout,
                interstitial_wait=max(0.0, float(args.interstitial_wait)),
            )
        else:
            profile_dir = (
                Path(args.profile_dir).expanduser() if args.profile_dir else default_profile_dir()
            )
            raw_res = run_chromium_driver(
                driver_name=driver_name,
                browser_exe=browser_exe,
                profile_dir=profile_dir,
                cdp_url=args.cdp_url,
                doi=doi or "",
                start_url=start_url,
                temp_pdf_path=temp_pdf_path,
                temp_dl_dir=temp_dl_dir,
                challenge_shot_path=challenge_shot_path,
                timeout=timeout,
                interstitial_wait=max(0.0, float(args.interstitial_wait)),
            )

        if not raw_res.get("ok"):
            reason = raw_res.get("reason") or "error"
            if reason not in (
                "exists",
                "challenge",
                "needs_login",
                "no_entitlement",
                "verify_failed",
                "not_found",
                "error",
            ):
                reason = "error"
            raw_res["reason"] = reason
            emit(raw_res)
            return 1

        if not temp_pdf_path.is_file() or temp_pdf_path.stat().st_size == 0:
            emit({"ok": False, "reason": "error", "driver": driver_name, "detail": "empty_download"})
            return 1

        # Verify PDF before saving to --out
        v_res = verify_pdf_mod.verify_pdf(str(temp_pdf_path), doi, args.title)
        if not v_res.get("ok"):
            emit(
                {
                    "ok": False,
                    "reason": "verify_failed",
                    "driver": driver_name,
                    "pdf_url": strip_query(raw_res.get("pdf_url")),
                    "method": raw_res.get("method"),
                    "verify": v_res,
                }
            )
            return 1

        # Re-check refusal to overwrite immediately prior to saving
        if out_path.exists():
            emit({"ok": False, "reason": "exists", "driver": driver_name, "path": str(out_path)})
            return 1

        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp_pdf_path, out_path)

        emit(
            {
                "ok": True,
                "reason": "ok",
                "driver": driver_name,
                "path": str(out_path),
                "bytes": out_path.stat().st_size,
                "pages": v_res.get("pages", 0),
                "pdf_url": strip_query(raw_res.get("pdf_url")),
                "method": raw_res.get("method"),
            }
        )
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "login":
        return cmd_login(args_list[1:])
    if args_list and args_list[0] == "detect":
        return cmd_detect(args_list[1:])
    if args_list and args_list[0] == "fetch":
        return cmd_fetch(args_list[1:])
    return cmd_fetch(args_list)


if __name__ == "__main__":
    raise SystemExit(main())
