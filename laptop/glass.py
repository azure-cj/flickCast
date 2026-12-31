"""Pictures over whatever is on the screen, with smooth see-through edges: what a flick to a side shows.

Each one has a window of its own, which clicks go through and which never gets the keyboard. The windows
and the thread that moves them are only there while something is shown.
"""

import ctypes
import logging
import threading
import time
from ctypes import wintypes

import windows

log = logging.getLogger("flickcast.glass")

LAYERED, TOPMOST, TRANSPARENT, TOOLWINDOW, NOACTIVATE = 0x80000, 0x8, 0x20, 0x80, 0x8000000
WS_POPUP, SW_SHOWNA, ULW_ALPHA, PM_REMOVE = 0x80000000, 8, 2, 1
OWN_ALPHA = 1 << 24  # of a BLENDFUNCTION: every dot says how see-through it is

PTR, INT, DWORD, HWND, HDC, BOOL = ctypes.c_void_p, ctypes.c_int, wintypes.DWORD, wintypes.HWND, wintypes.HDC, wintypes.BOOL
_user32, _gdi32, _dwmapi = windows._user32, windows._gdi32, windows._dwmapi
_CreateWindowEx = windows._declare(
    _user32, "CreateWindowExW", HWND, DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, DWORD, INT, INT, INT, INT, PTR, PTR, PTR, PTR)
_DestroyWindow = windows._declare(_user32, "DestroyWindow", BOOL, HWND)
_ShowWindow = windows._declare(_user32, "ShowWindow", BOOL, HWND, INT)
_UpdateLayeredWindow = windows._declare(
    _user32, "UpdateLayeredWindow", BOOL, HWND, PTR, PTR, PTR, HDC, PTR, DWORD, PTR, DWORD)
_PeekMessage = windows._declare(_user32, "PeekMessageW", BOOL, PTR, PTR, wintypes.UINT, wintypes.UINT, wintypes.UINT)
_DispatchMessage = windows._declare(_user32, "DispatchMessageW", ctypes.c_ssize_t, PTR)
_AlphaBlend = windows._declare(
    _gdi32, "GdiAlphaBlend", BOOL, HDC, INT, INT, INT, INT, HDC, INT, INT, INT, INT, DWORD)

HEIGHT = 416  # px from the top of the stage of 1280 x 720 to a skip: it leaves the subtitles free
COMES, LEAVES, FADES = 0.15, 0.19, 0.25  # seconds
SLAMS, JOLTS, SPLITS = 26, 13, 46  # px that its halves slip apart: when it comes, once more, and when it leaves


def _part(x):
    return max(0.0, min(1.0, x))


class _Picture:
    """picture: width, height and dots, as Page.draw() returns them."""

    def __init__(self, screen, scale, picture, stays):
        self.screen, self.scale, self.came = screen, scale, time.monotonic()
        self.put(picture, stays)

    def put(self, picture, stays):
        """Show this now, and stay for so many seconds from now on."""
        self.picture, self.stays, self.hit = picture, stays, time.monotonic()

    def leave(self):
        self.hit = min(self.hit, time.monotonic() - self.stays)

    def top(self, y):
        """The place on the screen of a height on the ring's stage, which is in the middle of it."""
        return self.screen.y + round((self.screen.height - 720 * self.scale) / 2 + y * self.scale)


class _Skip(_Picture):
    """Comes from the edge of the screen that the flick came from, cut in two, and slams together.
    way: 1 from the right, -1 from the left. Its picture has the left half above the right one."""

    def __init__(self, screen, scale, picture, stays, way):
        super().__init__(screen, scale, picture, stays)
        self.way = way

    def is_over(self, now):
        return now - self.hit > self.stays + LEAVES

    def place(self):
        """x, y, width and height of its window. It ends at the edge, or it would show on the next screen."""
        width, height, _ = self.picture
        room = round((SPLITS + JOLTS) * self.scale)
        x = self.screen.x + (self.screen.width - width if self.way > 0 else 0)
        return x, self.top(HEIGHT) - room, width, height // 2 + 2 * room

    def frame(self, now):
        """What to draw now: for each part its top in the picture, its height, and where it goes. And how solid."""
        width, height, _ = self.picture
        age, hit, room = now - self.came, now - self.hit, round((SPLITS + JOLTS) * self.scale)
        gone = _part((hit - self.stays) / LEAVES) ** 2
        away = (1 - _part(age / COMES)) ** 3 + gone
        slip = SLAMS * (1 - _part((age - 0.09) / 0.11)) ** 2 + SPLITS * gone
        if self.hit > self.came:
            slip += JOLTS * (1 - _part(hit / 0.15)) ** 2
        x, slip, half = round(1.04 * away * width) * self.way, round(slip * self.scale), height // 2
        # The left half lies on the edge of the right one, so that no line shows between them.
        return ((half, half, x, room + slip), (0, half, x, room - slip)), 255


class _Hint(_Picture):
    """Stands at the top of the screen."""

    def is_over(self, now):
        return now - self.hit > self.stays + FADES

    def place(self):
        width, height, _ = self.picture
        return self.screen.x + (self.screen.width - width) // 2, self.top(24), width, height

    def frame(self, now):
        shown = min(_part((now - self.came) / FADES), 1 - _part((now - self.hit - self.stays) / FADES))
        return ((0, self.picture[1], 0, 0),), round(255 * shown)


class _Window:
    """Draws one picture. Everything here belongs to the thread that makes it."""

    def __init__(self):
        self.hwnd = _CreateWindowEx(LAYERED | TOPMOST | TRANSPARENT | TOOLWINDOW | NOACTIVATE, "Static", "flickCast",
                                    WS_POPUP, 0, 0, 0, 0, None, None, None, None)
        self.picture = self.shown = self.source = self.canvas = None

    def draw(self, picture, place, frame):
        x, y, width, height = place
        parts, alpha = frame
        if self.picture is picture and self.shown == frame:
            return
        if self.picture is not picture:
            self._drop()
            self.picture = picture
            wide, tall, dots = picture
            self.source = windows.Canvas(wide, tall, 32).__enter__()
            ctypes.memmove(self.source.data, dots, min(len(dots), self.source.stride * tall))
            self.canvas = windows.Canvas(width, height, 32).__enter__()
        _gdi32.GdiFlush()
        ctypes.memset(self.canvas.data, 0, self.canvas.stride * height)
        for top, tall, left, down in parts:
            _AlphaBlend(self.canvas.dc, left, down, width, tall, self.source.dc, 0, top, width, tall, OWN_ALPHA | 255 << 16)
        _UpdateLayeredWindow(
            self.hwnd, None, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(width, height)), self.canvas.dc,
            ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(DWORD(OWN_ALPHA | alpha << 16)), ULW_ALPHA)
        if self.shown is None:
            _ShowWindow(self.hwnd, SW_SHOWNA)
        self.shown = frame

    def _drop(self):
        for canvas in (self.source, self.canvas):
            if canvas:
                canvas.__exit__()
        self.source = self.canvas = None

    def close(self):
        _DestroyWindow(self.hwnd)
        self._drop()


class Glass:
    def __init__(self):
        self._lock = threading.Lock()
        self._shown = {}  # -1 and 1 for the two sides, and "hint"
        self._thread = None

    def skip(self, screen, scale, picture, stays, way):
        """Show what a flick to a side did. More flicks to the same side only change what is there."""
        with self._lock:
            for place, item in self._shown.items():
                if place != way:
                    item.leave()
            there = self._shown.get(way)
            if there and there.screen == screen and not there.is_over(time.monotonic()):
                there.put(picture, stays)
            else:
                self._show(way, _Skip(screen, scale, picture, stays, way))

    def hint(self, screen, scale, picture, stays):
        with self._lock:
            self._show("hint", _Hint(screen, scale, picture, stays))

    def clear(self):
        """Take everything away at once."""
        with self._lock:
            self._shown = {}

    def _show(self, place, item):
        self._shown[place] = item
        if not self._thread:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        drawn = {}
        message = ctypes.create_string_buffer(64)  # a MSG
        try:
            while True:
                now = time.monotonic()
                with self._lock:
                    self._shown = {place: item for place, item in self._shown.items() if not item.is_over(now)}
                    if not self._shown:
                        self._thread = None
                        return
                    items = {place: (item.picture, item.place(), item.frame(now)) for place, item in self._shown.items()}
                for place in set(drawn) - set(items):
                    drawn.pop(place).close()
                for place, item in items.items():
                    if place not in drawn:
                        drawn[place] = _Window()
                    drawn[place].draw(*item)
                while _PeekMessage(message, None, 0, 0, PM_REMOVE):  # Windows waits for an answer to some
                    _DispatchMessage(message)
                if _dwmapi.DwmFlush():  # returns when the next picture of the screen is due
                    time.sleep(0.01)
        except Exception:
            log.exception("Nothing can be shown over this window")
            with self._lock:
                self._shown, self._thread = {}, None
        finally:
            for window in drawn.values():
                window.close()
