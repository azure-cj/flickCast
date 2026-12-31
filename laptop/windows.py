"""The laptop's open windows: which there are, what they look like, and showing one of them large."""

import ctypes
import logging
import os
import re
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor, TimeoutError as TookTooLong
from ctypes import wintypes
from dataclasses import dataclass, field

from desktop import activate  # noqa: F401 (part of what this module offers)

log = logging.getLogger("flickcast.windows")

GW_OWNER = 4
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_MAXIMIZEBOX = 0x00C00000, 0x00010000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x08000000
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
PW_RENDERFULLCONTENT = 2
SRCCOPY, HALFTONE, DI_NORMAL = 0x00CC0020, 4, 3
WM_GETICON, SMTO_ABORTIFHUNG = 0x7F, 2
GCLP_HICON, GCLP_HICONSM = -14, -34
SW_SHOWNORMAL, SW_SHOWMINIMIZED, SW_MAXIMIZE = 1, 2, 3
SW_SHOWNOACTIVATE, SW_SHOWMINNOACTIVE, SW_RESTORE = 4, 7, 9
WPF_ASYNCWINDOWPLACEMENT = 4
SWP_NOZORDER, SWP_NOACTIVATE, SWP_ASYNCWINDOWPOS = 0x4, 0x10, 0x4000
MONITOR_DEFAULTTONEAREST = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# The desktop, the taskbar, and the inner half of apps from the Store.
NOT_WINDOWS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}
STORE_FRAME = "ApplicationFrameWindow"
ICON_SIZE = 64


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_version = ctypes.WinDLL("version")
_visitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
HWND, HDC, HGDIOBJ, INT, UINT, PTR = (
    wintypes.HWND, wintypes.HDC, wintypes.HGDIOBJ, ctypes.c_int, wintypes.UINT, ctypes.c_void_p)


def _declare(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments
    return function


_EnumWindows = _declare(_user32, "EnumWindows", wintypes.BOOL, _visitor, wintypes.LPARAM)
_EnumChildWindows = _declare(_user32, "EnumChildWindows", wintypes.BOOL, HWND, _visitor, wintypes.LPARAM)
_GetWindow = _declare(_user32, "GetWindow", HWND, HWND, UINT)
_GetWindowLong = _declare(_user32, "GetWindowLongW", wintypes.LONG, HWND, INT)
_GetClassLongPtr = _declare(_user32, "GetClassLongPtrW", ctypes.c_size_t, HWND, INT)
_GetClassName = _declare(_user32, "GetClassNameW", INT, HWND, wintypes.LPWSTR, INT)
_GetWindowText = _declare(_user32, "GetWindowTextW", INT, HWND, wintypes.LPWSTR, INT)
_GetWindowRect = _declare(_user32, "GetWindowRect", wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_IsWindow = _declare(_user32, "IsWindow", wintypes.BOOL, HWND)
_IsWindowVisible = _declare(_user32, "IsWindowVisible", wintypes.BOOL, HWND)
_IsIconic = _declare(_user32, "IsIconic", wintypes.BOOL, HWND)
_IsZoomed = _declare(_user32, "IsZoomed", wintypes.BOOL, HWND)
_IsHungAppWindow = _declare(_user32, "IsHungAppWindow", wintypes.BOOL, HWND)
_GetForegroundWindow = _declare(_user32, "GetForegroundWindow", HWND)
_ShowWindowAsync = _declare(_user32, "ShowWindowAsync", wintypes.BOOL, HWND, INT)
_SetWindowPos = _declare(_user32, "SetWindowPos", wintypes.BOOL, HWND, HWND, INT, INT, INT, INT, UINT)
_GetWindowPlacement = _declare(_user32, "GetWindowPlacement", wintypes.BOOL, HWND, ctypes.POINTER(WINDOWPLACEMENT))
_SetWindowPlacement = _declare(_user32, "SetWindowPlacement", wintypes.BOOL, HWND, ctypes.POINTER(WINDOWPLACEMENT))
_MonitorFromWindow = _declare(_user32, "MonitorFromWindow", wintypes.HMONITOR, HWND, wintypes.DWORD)
_MonitorFromRect = _declare(_user32, "MonitorFromRect", wintypes.HMONITOR, ctypes.POINTER(wintypes.RECT), wintypes.DWORD)
_GetMonitorInfo = _declare(_user32, "GetMonitorInfoW", wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
_GetWindowThreadProcessId = _declare(
    _user32, "GetWindowThreadProcessId", wintypes.DWORD, HWND, ctypes.POINTER(wintypes.DWORD))
_SendMessageTimeout = _declare(
    _user32, "SendMessageTimeoutW", ctypes.c_ssize_t, HWND, UINT, wintypes.WPARAM, wintypes.LPARAM, UINT, UINT,
    ctypes.POINTER(ctypes.c_size_t))
_PrintWindow = _declare(_user32, "PrintWindow", wintypes.BOOL, HWND, HDC, UINT)
_DrawIconEx = _declare(
    _user32, "DrawIconEx", wintypes.BOOL, HDC, INT, INT, wintypes.HICON, INT, INT, UINT, wintypes.HBRUSH, UINT)
_CreateCompatibleDC = _declare(_gdi32, "CreateCompatibleDC", HDC, HDC)
_DeleteDC = _declare(_gdi32, "DeleteDC", wintypes.BOOL, HDC)
_CreateDIBSection = _declare(
    _gdi32, "CreateDIBSection", wintypes.HBITMAP, HDC, ctypes.POINTER(BITMAPINFOHEADER), UINT, ctypes.POINTER(PTR),
    wintypes.HANDLE, wintypes.DWORD)
_SelectObject = _declare(_gdi32, "SelectObject", HGDIOBJ, HDC, HGDIOBJ)
_DeleteObject = _declare(_gdi32, "DeleteObject", wintypes.BOOL, HGDIOBJ)
_SetStretchBltMode = _declare(_gdi32, "SetStretchBltMode", INT, HDC, INT)
_StretchBlt = _declare(
    _gdi32, "StretchBlt", wintypes.BOOL, HDC, INT, INT, INT, INT, HDC, INT, INT, INT, INT, wintypes.DWORD)
_DwmGetWindowAttribute = _declare(_dwmapi, "DwmGetWindowAttribute", ctypes.c_long, HWND, wintypes.DWORD, PTR, wintypes.DWORD)
_OpenProcess = _declare(_kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_CloseHandle = _declare(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_QueryFullProcessImageName = _declare(
    _kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD))
_GetFileVersionInfoSize = _declare(
    _version, "GetFileVersionInfoSizeW", wintypes.DWORD, wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD))
_GetFileVersionInfo = _declare(
    _version, "GetFileVersionInfoW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, PTR)
_VerQueryValue = _declare(
    _version, "VerQueryValueW", wintypes.BOOL, PTR, wintypes.LPCWSTR, ctypes.POINTER(PTR), ctypes.POINTER(UINT))


@dataclass
class Window:
    hwnd: int
    title: str
    app: str
    minimised: bool = False
    picture: bytes | None = field(default=None, repr=False)  # a BMP file, if it could be taken
    small: bytes | None = field(default=None, repr=False)  # the same, just large enough for a card
    icon: bytes | None = field(default=None, repr=False)  # a PNG file


def _text(read, hwnd, size=256):
    buffer = ctypes.create_unicode_buffer(size)
    read(hwnd, buffer, size)
    return buffer.value


def _walk(enumerate_windows, *before):
    found = []
    enumerate_windows(*before, _visitor(lambda hwnd, _: found.append(hwnd) or True), 0)
    return found


def _in_alt_tab(hwnd):
    """The rules Windows itself uses, as far as they are known."""
    if not _IsWindowVisible(hwnd):
        return False
    more = _GetWindowLong(hwnd, GWL_EXSTYLE)
    if not more & WS_EX_APPWINDOW and (_GetWindow(hwnd, GW_OWNER) or more & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)):
        return False
    # Cloaked: there, but not shown. Windows of another virtual desktop and sleeping Store apps.
    cloaked = wintypes.DWORD()
    _DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
    return not cloaked.value and _text(_GetClassName, hwnd) not in NOT_WINDOWS


def _process(hwnd):
    pid = wintypes.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _program(hwnd):
    """The path of the program behind a window, or "" if Windows doesn't tell."""
    pid = _process(hwnd)
    if _text(_GetClassName, hwnd) == STORE_FRAME:  # drawn by Windows around the app's own window
        # A minimised one has nothing inside, and "Application Frame Host" would tell nobody anything.
        pid = next((p for p in map(_process, _walk(_EnumChildWindows, hwnd)) if p != pid), 0)
    handle = _OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        return path.value if _QueryFullProcessImageName(handle, 0, path, ctypes.byref(size)) else ""
    finally:
        _CloseHandle(handle)


_names = {}


def _program_name(path):
    """What a program calls itself, such as "Microsoft Edge"."""
    if path not in _names:
        _names[path] = _described(path) or os.path.splitext(os.path.basename(path))[0]
    return _names[path]


def _described(path):
    size = _GetFileVersionInfoSize(path, None) if path else 0
    data = ctypes.create_string_buffer(size)
    value, length = PTR(), UINT()
    if not size or not _GetFileVersionInfo(path, 0, size, data):
        return ""
    if not _VerQueryValue(data, r"\VarFileInfo\Translation", ctypes.byref(value), ctypes.byref(length)):
        return ""
    language, page = struct.unpack("<HH", ctypes.string_at(value, 4))
    key = rf"\StringFileInfo\{language:04x}{page:04x}\FileDescription"
    if not _VerQueryValue(data, key, ctypes.byref(value), ctypes.byref(length)) or not length.value:
        return ""
    return ctypes.wstring_at(value, length.value).split("\0")[0].strip()


def short_title(title, app):
    """Without the program's name at the end: "Notes - Microsoft Word" becomes "Notes"."""
    parts = re.split(r"\s+[-–—|]\s+", title.strip())
    known = set(re.findall(r"\w+", app.lower()))
    if len(parts) > 1 and known & set(re.findall(r"\w+", parts[-1].lower())):
        # Taken from the title itself, so that what stands between the other parts stays.
        return title.strip()[:title.strip().rindex(parts[-1])].rstrip(" -–—|\t\u200b") or title.strip()
    return title.strip()


def in_order(skip=()):
    """The windows Alt+Tab would offer, the last used one first."""
    return [hwnd for hwnd in _walk(_EnumWindows) if hwnd not in skip and _in_alt_tab(hwnd) and _text(_GetWindowText, hwnd)]


def look_at(hwnds, largest, card, patience=0.9):
    """Describe windows and take their pictures: one no larger than "largest", and one that just
    covers a card. A window that doesn't answer in time gets none."""
    found = [Window(hwnd, _text(_GetWindowText, hwnd), "", bool(_IsIconic(hwnd))) for hwnd in hwnds]
    for window in found:
        window.app = _program_name(_program(window.hwnd))
        window.title = short_title(window.title, window.app)
    pool = ThreadPoolExecutor(4)
    # Asking for a picture waits for the window, and a stuck program would never answer.
    asked = [(w, pool.submit(pictures, w.hwnd, largest, card), pool.submit(icon, w.hwnd)) for w in found]
    for window, seen, sign in asked:
        try:
            window.picture, window.small = seen.result(patience)
            window.icon = sign.result(patience)
        except TookTooLong:
            log.info("%s did not show itself in time", window.app or "A window")
    pool.shutdown(wait=False, cancel_futures=True)
    return found


class Canvas:
    """A bitmap in memory that Windows can draw on."""

    def __init__(self, width, height, bits):
        self.width, self.height, self.bits = width, height, bits
        self.stride = (width * bits // 8 + 3) & ~3
        # A negative height puts the first line at the top.
        self.header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, bits, 0,
                                       self.stride * height)
        self.data = PTR()

    def __enter__(self):
        self.dc = _CreateCompatibleDC(None)
        self.bitmap = _CreateDIBSection(self.dc, ctypes.byref(self.header), 0, ctypes.byref(self.data), None, 0)
        if not self.bitmap:
            _DeleteDC(self.dc)
            raise MemoryError("Windows has no room for a picture")
        self.before = _SelectObject(self.dc, self.bitmap)
        return self

    def __exit__(self, *_):
        _SelectObject(self.dc, self.before)
        _DeleteObject(self.bitmap)
        _DeleteDC(self.dc)

    def read(self):
        _gdi32.GdiFlush()
        return ctypes.string_at(self.data, self.stride * self.height)


def _frame(hwnd):
    """(whole window, the part one can see). Around it is an invisible edge for the mouse."""
    whole, seen = wintypes.RECT(), wintypes.RECT()
    if not _GetWindowRect(hwnd, ctypes.byref(whole)):
        return None
    if _DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(seen), ctypes.sizeof(seen)):
        seen = whole
    return whole, seen


def pictures(hwnd, largest, card):
    """What a window looks like, also behind others, as two BMP files. (None, None) if there is nothing to see."""
    frame = _frame(hwnd)
    if not frame or _IsIconic(hwnd) or _IsHungAppWindow(hwnd):
        return None, None
    whole, seen = frame
    if _IsZoomed(hwnd):  # a maximised window reaches past its screen, and past what it says here
        info = MONITORINFO(ctypes.sizeof(MONITORINFO))
        if _GetMonitorInfo(_MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info)):
            work = info.rcWork
            seen = wintypes.RECT(max(seen.left, work.left), max(seen.top, work.top),
                                 min(seen.right, work.right), min(seen.bottom, work.bottom))
    width, height = seen.right - seen.left, seen.bottom - seen.top
    if width < 1 or height < 1:
        return None, None

    def copy(scale):
        with Canvas(max(1, round(width * scale)), max(1, round(height * scale)), 24) as kept:
            _SetStretchBltMode(kept.dc, HALFTONE)
            _StretchBlt(kept.dc, 0, 0, kept.width, kept.height, drawn.dc,
                        seen.left - whole.left, seen.top - whole.top, width, height, SRCCOPY)
            pixels = kept.read()
            return struct.pack("<2sIII", b"BM", 54 + len(pixels), 0, 54) + bytes(kept.header) + pixels

    with Canvas(whole.right - whole.left, whole.bottom - whole.top, 32) as drawn:
        if not _PrintWindow(hwnd, drawn.dc, PW_RENDERFULLCONTENT):
            return None, None
        return (copy(min(1, largest[0] / width, largest[1] / height)),
                copy(min(1, max(card[0] / width, card[1] / height))))


def _png(width, height, rgba):
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    lines = b"".join(b"\0" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + part(b"IDAT", zlib.compress(lines, 1)) + part(b"IEND", b""))


def icon(hwnd):
    """A window's icon as a PNG file, or None."""
    handle = 0
    for size in (1, 2, 0):  # big, small as the taskbar has it, small
        answer = ctypes.c_size_t()
        _SendMessageTimeout(hwnd, WM_GETICON, size, 0, SMTO_ABORTIFHUNG, 100, ctypes.byref(answer))
        handle = handle or answer.value
    handle = handle or _GetClassLongPtr(hwnd, GCLP_HICON) or _GetClassLongPtr(hwnd, GCLP_HICONSM)
    if not handle:
        return None
    with Canvas(ICON_SIZE, ICON_SIZE, 32) as drawn:
        if not _DrawIconEx(drawn.dc, 0, 0, handle, ICON_SIZE, ICON_SIZE, 0, None, DI_NORMAL):
            return None
        pixels = bytearray(drawn.read())
    if not any(pixels[3::4]):  # an old icon says nothing about what is see-through
        pixels[3::4] = bytes(255 if any(pixels[i:i + 3]) else 0 for i in range(0, len(pixels), 4))
    for i in range(0, len(pixels), 4):
        blue, green, red, solid = pixels[i:i + 4]
        if solid:  # Windows has already multiplied the colours with it
            pixels[i:i + 3] = bytes(min(255, c * 255 // solid) for c in (red, green, blue))
    return _png(ICON_SIZE, ICON_SIZE, bytes(pixels))


# --- showing one of them ------------------------------------------------------


def exists(hwnd):
    return bool(_IsWindow(hwnd))


def in_front():
    return _GetForegroundWindow()


def title_and_program(hwnd):
    """The whole title of a window, and a name of its program that is also in the one it gives itself for
    Windows: its file's, such as "msedge", or that of an app from the Store, such as "Microsoft.ZuneVideo"."""
    path = _program(hwnd)
    store = re.search(r"\\WindowsApps\\([^_\\]+)_", path)
    return _text(_GetWindowText, hwnd, 512), store[1] if store else os.path.splitext(os.path.basename(path))[0]


def _placement(hwnd):
    place = WINDOWPLACEMENT(ctypes.sizeof(WINDOWPLACEMENT))
    return place if _GetWindowPlacement(hwnd, ctypes.byref(place)) else None


def _monitor(handle):
    info = MONITORINFO(ctypes.sizeof(MONITORINFO))
    _GetMonitorInfo(handle, ctypes.byref(info))
    return info.rcMonitor


def _on_a_screen(rect, home):
    """Where a window belongs that stood at rect: right there, unless its screen (home) is gone. Then
    it is moved to the nearest one, or it would be open but nowhere to be seen."""
    screen = _monitor(_MonitorFromRect(ctypes.byref(rect), MONITOR_DEFAULTTONEAREST))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if bytes(screen) == bytes(home):
        return rect.left, rect.top, width, height
    return (max(screen.left, min(rect.left, screen.right - width)),
            max(screen.top, min(rect.top, screen.bottom - height)), width, height)


class Large:
    """A window that fills a screen for a while, and then goes back to how it was.
    refused: Windows doesn't let us, because its program runs as administrator."""

    def __init__(self, hwnd, screen):
        self.hwnd = hwnd
        self.refused = False
        self._before = self._rect = None
        place = _placement(hwnd)
        frame = _frame(hwnd)
        if not place or not frame:
            return
        minimised = place.showCmd == SW_SHOWMINIMIZED
        here = self._is_on(screen)
        whole = frame[0]
        fills = (whole.left <= screen.x and whole.top <= screen.y
                 and whole.right >= screen.x + screen.width and whole.bottom >= screen.y + screen.height)
        self._maximised = bool(_GetWindowLong(hwnd, GWL_STYLE) & WS_MAXIMIZEBOX)
        if here and not minimised and (_IsZoomed(hwnd) or fills or not self._maximised):
            return  # it is as large as it gets
        if (minimised or not here) and not _ShowWindowAsync(hwnd, SW_RESTORE):
            self.refused = True
            return
        self._before = place
        if place.showCmd == SW_SHOWNORMAL:
            self._rect = whole  # Windows doesn't count half of the screen as a window's normal place
            self._home = _monitor(_MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST))
        if not here:
            self._move_to(screen)
        if self._maximised:
            _ShowWindowAsync(hwnd, SW_MAXIMIZE)

    def _is_on(self, screen):
        here = _monitor(_MonitorFromWindow(self.hwnd, MONITOR_DEFAULTTONEAREST))
        return (here.left, here.top) == (screen.x, screen.y)

    def _move_to(self, screen):
        # A maximised window can't move to another screen, and maximising it there needs it to be there.
        _ShowWindowAsync(self.hwnd, SW_RESTORE)
        place = self._before.rcNormalPosition
        width = min(place.right - place.left, screen.width)
        height = min(place.bottom - place.top, screen.height)
        _SetWindowPos(self.hwnd, None, screen.x + (screen.width - width) // 2, screen.y + (screen.height - height) // 2,
                      width, height, SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)

    def put_back(self):
        """Undo it, unless the user has changed the window since."""
        before, self._before = self._before, None
        now = _placement(self.hwnd) if before else None
        if not now or self._maximised and not _IsZoomed(self.hwnd) or now.showCmd == SW_SHOWMINIMIZED:
            return
        if before.showCmd == SW_MAXIMIZE:  # on another screen, and a maximised window doesn't move there
            _ShowWindowAsync(self.hwnd, SW_SHOWNOACTIVATE)
        before.flags |= WPF_ASYNCWINDOWPLACEMENT
        before.showCmd = {SW_SHOWMINIMIZED: SW_SHOWMINNOACTIVE, SW_SHOWNORMAL: SW_SHOWNOACTIVATE}.get(
            before.showCmd, before.showCmd)
        _SetWindowPlacement(self.hwnd, ctypes.byref(before))
        if self._rect:
            _SetWindowPos(self.hwnd, None, *_on_a_screen(self._rect, self._home),
                          SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)
