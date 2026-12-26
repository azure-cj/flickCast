"""The full-screen window that the ring is drawn in: Edge, which every Windows 11 has, showing our own page.

It waits out of sight, because opening it takes two seconds. The page comes from this program,
over an address that only this laptop can reach and that holds a secret, since the pictures of
the windows are private.
"""

import ctypes
import json
import logging
import os
import queue
import secrets
import subprocess
import tempfile
import threading
import time
import winreg
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from desktop import activate, wait_until

log = logging.getLogger("flickcast.page")

FOLDER = Path(__file__).resolve().parent / "page"
FILES = {"": ("ring.html", "text/html; charset=utf-8"), "ring.css": ("ring.css", "text/css; charset=utf-8"),
         "ring.js": ("ring.js", "text/javascript; charset=utf-8")}
WINDOW_CLASS = "Chrome_WidgetWin_1"
EDGE_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"

GWL_EXSTYLE, WS_EX_LAYERED, LWA_ALPHA = -20, 0x80000, 2
HWND_TOPMOST = -1
SW_HIDE = 0
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x10, 0x40
JOB_LIMITS, KILL_ON_CLOSE = 9, 0x2000

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_visitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_visitor, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
_user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, ctypes.c_ubyte, wintypes.DWORD]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]


class PageError(Exception):
    """The ring's window did not open. The message says why."""


class JOB_LIMIT(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [
        ("times", ctypes.c_int64 * 2), ("LimitFlags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2),
        ("processes", wintypes.DWORD), ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD * 2),
        ("counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4),
    ]


assert ctypes.sizeof(JOB_LIMIT) == 144


def _ends_with_us():
    """A job for programs that have to end when this one does, however that happens."""
    job = _kernel32.CreateJobObjectW(None, None)
    limit = JOB_LIMIT(LimitFlags=KILL_ON_CLOSE)
    _kernel32.SetInformationJobObject(job, JOB_LIMITS, ctypes.byref(limit), ctypes.sizeof(limit))
    return job


def find_edge():
    try:
        path = winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, EDGE_KEY)
    except OSError:
        path = ""
    if not os.path.isfile(path):
        raise PageError("Microsoft Edge was not found, and the ring needs it.")
    return path


class Page:
    """on_key gets what someone does on the laptop's keyboard or mouse. on_gone: the window was closed."""

    def __init__(self, on_key=lambda order: None, on_gone=lambda: None, profile=None):
        self.on_key, self.on_gone = on_key, on_gone
        self.profile = Path(profile or Path(tempfile.gettempdir()) / "flickCast-ring")
        self._files = {}
        self._orders = None  # a queue, while the page is connected
        self._number = 0
        self._done = set()
        self._news = threading.Condition()
        self._starting = threading.Lock()
        self._proc = self._window = self._server = self._job = None
        self.is_showing = False

    # --- the window ---

    @property
    def ready(self):
        return self._orders is not None and self._window is not None and self._proc.poll() is None

    def start(self, timeout=15):
        """Open the window out of sight, unless it is there already. Returns once it can be used."""
        with self._starting:
            if self.ready:
                return
            self.stop()
            self._server = _Server(self)
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
            hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=SW_HIDE)
            self._proc = proc = subprocess.Popen(
                [find_edge(), f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check",
                 "--edge-kiosk-type=fullscreen", "--kiosk-idle-timeout-minutes=0", "--kiosk", self._server.url,
                 # It shows one page of our own, so it can do without everything else.
                 "--disable-extensions", "--disable-component-extensions-with-background-pages",
                 "--disable-background-networking", "--disable-component-update", "--disable-sync",
                 "--disable-default-apps", "--renderer-process-limit=1", "--hide-crash-restore-bubble",
                 "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                 "--disable-features=CalculateNativeWinOcclusion,Translate,msHubApps,msEdgeSidebarV2,msImplicitSignin"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                startupinfo=hidden, creationflags=subprocess.NORMAL_PRIORITY_CLASS)
            self._job = self._job or _ends_with_us()
            _kernel32.AssignProcessToJobObject(self._job, int(proc._handle))
            wait_until(lambda: proc.poll() is not None or self._orders and self._find_window(), timeout)
            if not self.ready:
                self.stop()
                raise PageError("The ring's window did not open.")
            style = _user32.GetWindowLongW(self._window, GWL_EXSTYLE)
            _user32.SetWindowLongW(self._window, GWL_EXSTYLE, style | WS_EX_LAYERED)
            self._see_through(0)
            threading.Thread(target=self._watch, args=(proc,), daemon=True).start()

    def _watch(self, proc):
        proc.wait()
        if self._proc is proc:
            log.info("The ring's window was closed")
            self._window = self._proc = None
            self.is_showing = False
            self.on_gone()

    def _find_window(self):
        def visit(hwnd, _):
            pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self._proc.pid and _user32.GetWindowTextLengthW(hwnd):
                _user32.GetClassNameW(hwnd, name, 64)
                if name.value == WINDOW_CLASS:
                    self._window = hwnd
            return self._window is None

        _user32.EnumWindows(_visitor(visit), 0)
        return self._window

    def stop(self):
        proc, self._proc = self._proc, None
        server, self._server = self._server, None
        self._window = self._orders = None
        self.is_showing = False
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait()
        if server:
            server.shutdown()
            server.server_close()

    @property
    def window(self):
        return self._window

    def rect(self):
        rect = wintypes.RECT()
        if not self._window or not _user32.GetWindowRect(self._window, ctypes.byref(rect)):
            return None
        return rect.left, rect.top, rect.right, rect.bottom

    def _see_through(self, alpha):
        _user32.SetLayeredWindowAttributes(self._window, 0, round(alpha * 255), LWA_ALPHA)

    def _fade(self, begin, end, seconds):
        began = time.monotonic()
        while (passed := time.monotonic() - began) < seconds:
            self._see_through(begin + (end - begin) * passed / seconds)
            time.sleep(0.01)
        self._see_through(end)

    def cover(self, screen):
        """Go above everything else on a screen, but see-through: the page only draws while its
        window is shown, and the first time takes it a moment."""
        self.is_showing = True
        self._see_through(0)
        _user32.SetWindowPos(self._window, HWND_TOPMOST, screen.x, screen.y, screen.width, screen.height,
                             SWP_SHOWWINDOW | SWP_NOACTIVATE)

    def appear(self, seconds=0.0):
        """Become visible, after cover()."""
        activate(self._window)
        self._fade(0, 1, seconds)

    def vanish(self, seconds=0.0):
        self.is_showing = False
        if self._window:
            self._fade(1, 0, seconds)
            _user32.ShowWindow(self._window, SW_HIDE)

    # --- talking to the page ---

    def send(self, do, **more):
        """Tell the page what to show. The number that comes back is for done()."""
        with self._news:
            self._number += 1
            number, orders = self._number, self._orders
        if orders:
            orders.put({"do": do, "number": number, **more})
        return number

    def done(self, number, timeout):
        """Wait until the page has finished an order. False if it takes too long."""
        with self._news:
            done = self._news.wait_for(lambda: number in self._done or self._orders is None, timeout)
            self._done.discard(number)
            return done and self._orders is not None

    def keep(self, name, data):
        """Hold a picture for the page to fetch. Returns its address."""
        self._files[name] = data
        return f"picture/{name}"

    def forget(self, but=()):
        for name in set(self._files) - set(but):
            self._files.pop(name, None)


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "flickCast", ""

    def _name(self):
        """The part of the address after the secret, or None if this is not our own page asking."""
        start = f"/{self.server.secret}/"
        # Checking the host keeps out websites that point a name of theirs at this laptop.
        if self.headers.get("Host") != self.server.host or not self.path.startswith(start):
            self.send_error(404)
            return None
        return self.path[len(start):]

    def do_GET(self):
        name = self._name()
        if name is None:
            return
        if name == "orders":
            self._orders()
        elif name in FILES:
            file, kind = FILES[name]
            self._answer((FOLDER / file).read_bytes(), kind)
        else:
            data = self.server.page._files.get(name.removeprefix("picture/"))
            if data is None:
                self.send_error(404)
            else:
                self._answer(data, "image/png" if data.startswith(b"\x89PNG") else "image/bmp")

    def do_POST(self):
        name = self._name()
        if name not in ("did", "key"):
            return
        about = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
        self.send_response(204)
        self.end_headers()
        page = self.server.page
        if name == "key":
            page.on_key(about)
            return
        with page._news:
            page._done.add(about["number"])
            page._news.notify_all()

    def _answer(self, data, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def _orders(self):
        """Stays open for as long as the page does, and passes on what it should show."""
        page, orders = self.server.page, queue.SimpleQueue()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.flush()
        page._orders = orders
        try:
            while page._orders is orders:
                try:
                    line = f"data: {json.dumps(orders.get(timeout=20))}\n\n"
                except queue.Empty:
                    line = ":\n\n"  # nothing new, but this finds out when the page is gone
                self.wfile.write(line.encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with page._news:
                if page._orders is orders:
                    page._orders = None
                page._news.notify_all()

    def log_message(self, *_):
        pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, page):
        self.page = page
        self.secret = secrets.token_hex(16)
        super().__init__(("127.0.0.1", 0), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}/{self.secret}/"

    def handle_error(self, request, client_address):
        log.debug("The page hung up", exc_info=True)
