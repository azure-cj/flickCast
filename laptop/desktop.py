"""Bring a window to the front, and move through Windows' own Alt+Tab list."""

import ctypes
import threading
import time
from ctypes import wintypes

SHIFT, CTRL, ALT, TAB, ENTER = 0x10, 0x11, 0x12, 0x09, 0x0D
ARROWS = LEFT, RIGHT = 0x25, 0x27
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEY_OF_ITS_OWN, KEY_UP = 0x1, 0x2  # and not the arrow on the number pad
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
DWMWA_CLOAKED = 14
LIST_WINDOWS = {"XamlExplorerHostIslandWindow", "MultitaskingViewFrame"}  # Windows 11 and 10


class ListError(Exception):
    """Windows did not open its window list. The message says why."""


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEY_OR_MOUSE(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _KEY_OR_MOUSE)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
_user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]
_dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
]


def _press(*keys):
    """Press these keys together. Returns False if Windows didn't take them."""
    strokes = [(key, 0) for key in keys] + [(key, KEY_UP) for key in reversed(keys)]
    events = (INPUT * len(strokes))()
    for event, (key, flags) in zip(events, strokes):
        event.type = INPUT_KEYBOARD
        flags |= KEY_OF_ITS_OWN if key in ARROWS else 0
        event.u.ki = KEYBDINPUT(key, _user32.MapVirtualKeyW(key, 0), flags, 0, 0)
    return _user32.SendInput(len(events), events, ctypes.sizeof(INPUT)) == len(events)


def press_arrow(right):
    return _press(RIGHT if right else LEFT)


def wait_until(condition, seconds):
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def activate(hwnd):
    """Give a window the keyboard, and put it above all others that are not always on top.

    Windows lets only the program that had the last input do this, so send an empty one first.
    """
    still = INPUT(INPUT_MOUSE)
    _user32.SendInput(1, ctypes.byref(still), ctypes.sizeof(INPUT))
    _user32.SetForegroundWindow(hwnd)


def bring_to_front(hwnd):
    activate(hwnd)
    # In case Windows still refuses: on top for a moment puts it above the others.
    for place in (HWND_TOPMOST, HWND_NOTOPMOST):
        _user32.SetWindowPos(hwnd, place, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


class WindowList:
    """The list that Ctrl+Alt+Tab opens. It stays open without holding any keys."""

    def __init__(self, pick_after=1.5):
        self.pick_after = pick_after
        self._lock = threading.Lock()
        self._timer = None

    def _in_front(self):
        """The list's window if it is in front, though it may be hidden."""
        hwnd = _user32.GetForegroundWindow()
        name = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, name, 64)
        return hwnd if name.value in LIST_WINDOWS else None

    def is_open(self):
        # Keys go to whatever is in front, so every one of them depends on this check.
        hwnd = self._in_front()
        if not hwnd or not _user32.IsWindowVisible(hwnd):
            return False
        # After Esc the list stays in front, but hidden.
        cloaked = wintypes.DWORD()
        _dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
        return not cloaked.value

    def move(self, forward):
        """Highlight the next or previous window. It opens once nothing has moved for a while."""
        with self._lock:
            back = [] if forward else [SHIFT]
            if self.is_open():
                _press(*back, TAB)
            else:
                # Like Alt+Tab, this highlights the next window right away.
                _press(CTRL, ALT, *back, TAB)
                self._wait_for_list()
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.pick_after, self.pick)
            self._timer.daemon = True
            self._timer.start()

    def _wait_for_list(self):
        if not wait_until(self.is_open, 1.5):
            raise ListError(
                "Windows did not open the window list. Is the laptop locked, or is a "
                "program that runs as administrator in front?"
            )
        time.sleep(0.15)  # it misses keys that come sooner

    def pick(self):
        """Go to the highlighted window, if the list is open."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            if self.is_open():
                _press(ENTER)
                # Closing the mirror before the switch is done would leave no window active.
                wait_until(lambda: not self._in_front(), 0.7)
