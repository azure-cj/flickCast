"""Find the monitors Windows is using, and pick the one for the mirror.

scrcpy opens fullscreen on whichever monitor its window starts on, so all we
need is the top-left corner of that monitor in physical pixels.
"""

import ctypes
import re
from ctypes import wintypes
from dataclasses import dataclass

QDC_ONLY_ACTIVE_PATHS = 0x2
ERROR_ACCESS_DENIED = 5
ERROR_INSUFFICIENT_BUFFER = 122
GET_SOURCE_NAME = 1
GET_TARGET_NAME = 2
MONITORINFOF_PRIMARY = 0x1
PER_MONITOR_AWARE_V2 = -4

# DISPLAYCONFIG_VIDEO_OUTPUT_TECHNOLOGY
HDMI = 5
INTERNAL = {6, 11, 13, 0x80000000}  # LVDS, embedded DisplayPort, embedded UDI, internal
TECH_NAMES = {0: "VGA", 4: "DVI", 5: "HDMI", 10: "DisplayPort", 15: "Miracast"}


class DisplayError(Exception):
    """No monitor could be picked. The message says what to do about it."""


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]


class PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32),
        ("statusFlags", ctypes.c_uint32),
    ]


class PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32),
        ("outputTechnology", ctypes.c_uint32),
        ("rotation", ctypes.c_uint32),
        ("scaling", ctypes.c_uint32),
        ("refreshRate", RATIONAL),
        ("scanLineOrdering", ctypes.c_uint32),
        ("targetAvailable", wintypes.BOOL),
        ("statusFlags", ctypes.c_uint32),
    ]


class PATH_INFO(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", PATH_SOURCE_INFO),
        ("targetInfo", PATH_TARGET_INFO),
        ("flags", ctypes.c_uint32),
    ]


class MODE_INFO(ctypes.Structure):
    # The union is never read here; it only has to have the right size (48 bytes).
    _fields_ = [
        ("infoType", ctypes.c_uint32),
        ("id", ctypes.c_uint32),
        ("adapterId", LUID),
        ("union", ctypes.c_uint64 * 6),
    ]


class DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("size", ctypes.c_uint32),
        ("adapterId", LUID),
        ("id", ctypes.c_uint32),
    ]


class SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("viewGdiDeviceName", wintypes.WCHAR * 32)]


class TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DEVICE_INFO_HEADER),
        ("flags", ctypes.c_uint32),
        ("outputTechnology", ctypes.c_uint32),
        ("edidManufactureId", ctypes.c_uint16),
        ("edidProductCodeId", ctypes.c_uint16),
        ("connectorInstance", ctypes.c_uint32),
        ("monitorFriendlyDeviceName", wintypes.WCHAR * 64),
        ("monitorDevicePath", wintypes.WCHAR * 128),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


# A wrong size here would make Windows write past the end of a buffer.
assert ctypes.sizeof(PATH_INFO) == 72
assert ctypes.sizeof(MODE_INFO) == 64
assert ctypes.sizeof(SOURCE_DEVICE_NAME) == 84
assert ctypes.sizeof(TARGET_DEVICE_NAME) == 420


@dataclass(frozen=True)
class Display:
    index: int
    name: str
    connection: str
    internal: bool
    primary: bool
    duplicated: bool
    x: int
    y: int
    width: int
    height: int

    def describe(self):
        notes = [self.connection]
        if self.primary:
            notes.append("main display")
        if self.duplicated:
            notes.append("duplicated")
        return (
            f"[{self.index}] {self.name}  {self.width}x{self.height} "
            f"at ({self.x}, {self.y})  {', '.join(notes)}"
        )


def use_physical_pixels():
    """Make this process DPI aware, so rectangles match what scrcpy uses."""
    user32 = ctypes.windll.user32
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(PER_MONITOR_AWARE_V2))


def _active_paths():
    user32 = ctypes.windll.user32
    for _ in range(3):  # the layout can change between the two calls
        path_count, mode_count = ctypes.c_uint32(), ctypes.c_uint32()
        err = user32.GetDisplayConfigBufferSizes(
            QDC_ONLY_ACTIVE_PATHS, ctypes.byref(path_count), ctypes.byref(mode_count)
        )
        if err:
            break
        paths = (PATH_INFO * path_count.value)()
        modes = (MODE_INFO * mode_count.value)()
        err = user32.QueryDisplayConfig(
            QDC_ONLY_ACTIVE_PATHS,
            ctypes.byref(path_count), paths,
            ctypes.byref(mode_count), modes,
            None,
        )
        if err == 0:
            return list(paths[: path_count.value])
        if err != ERROR_INSUFFICIENT_BUFFER:
            break
    if err == ERROR_ACCESS_DENIED:
        raise DisplayError("The laptop is locked. Unlock it, then flick again.")
    raise DisplayError(f"Windows could not read the display layout (error {err}).")


def _device_info(struct_type, info_type, adapter, ident):
    info = struct_type()
    info.header.type = info_type
    info.header.size = ctypes.sizeof(info)
    info.header.adapterId = adapter
    info.header.id = ident
    err = ctypes.windll.user32.DisplayConfigGetDeviceInfo(ctypes.byref(info))
    return None if err else info


def _monitor_rects():
    """GDI device name -> (left, top, right, bottom, is_primary)."""
    rects = {}
    proc_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
        ctypes.POINTER(wintypes.RECT), wintypes.LPARAM,
    )
    user32 = ctypes.windll.user32
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
    user32.EnumDisplayMonitors.argtypes = [
        wintypes.HDC, ctypes.POINTER(wintypes.RECT), proc_type, wintypes.LPARAM,
    ]

    def visit(monitor, _hdc, _rect, _data):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcMonitor
            rects[info.szDevice] = (
                r.left, r.top, r.right, r.bottom, bool(info.dwFlags & MONITORINFOF_PRIMARY)
            )
        return True

    user32.EnumDisplayMonitors(None, None, proc_type(visit), 0)
    return rects


def list_displays():
    """Every monitor currently showing a picture, left to right."""
    rects = _monitor_rects()
    found = []
    for path in _active_paths():
        source = _device_info(
            SOURCE_DEVICE_NAME, GET_SOURCE_NAME, path.sourceInfo.adapterId, path.sourceInfo.id
        )
        if source is None or source.viewGdiDeviceName not in rects:
            continue
        target = _device_info(
            TARGET_DEVICE_NAME, GET_TARGET_NAME, path.targetInfo.adapterId, path.targetInfo.id
        )
        tech = path.targetInfo.outputTechnology
        internal = tech in INTERNAL
        name = target.monitorFriendlyDeviceName if target else ""
        found.append({
            "gdi": source.viewGdiDeviceName,
            "name": name or ("Laptop screen" if internal else "Unnamed display"),
            "connection": "built-in" if internal else TECH_NAMES.get(tech, f"type {tech}"),
            "internal": internal,
            "rect": rects[source.viewGdiDeviceName],
        })
    found.sort(key=lambda d: (d["rect"][0], d["rect"][1], not d["internal"], d["name"]))
    gdi_names = [d["gdi"] for d in found]
    return [
        Display(
            index=i, name=d["name"], connection=d["connection"], internal=d["internal"],
            primary=d["rect"][4], duplicated=gdi_names.count(d["gdi"]) > 1,
            x=d["rect"][0], y=d["rect"][1],
            width=d["rect"][2] - d["rect"][0], height=d["rect"][3] - d["rect"][1],
        )
        for i, d in enumerate(found)
    ]


def pick_screen(displays, wanted="laptop"):
    """Choose a monitor: 'laptop', 'tv', a number from list_displays(), or part of its name."""
    wanted = wanted.strip()
    if wanted.lower() == "laptop":
        candidates = [d for d in displays if d.internal]
        if not candidates:
            raise DisplayError("The laptop's own screen is off. Open the lid, and check Win+P.")
        return candidates[0]
    if wanted.lower() == "tv":
        external = [d for d in displays if not d.internal]
        candidates = [d for d in external if d.connection == "HDMI"] or external
        if not candidates:
            raise DisplayError(
                "The TV is not connected. Turn it on, switch it to the laptop's HDMI "
                "input, and check that Win+P is set to Extend."
            )
        if len(candidates) > 1:
            names = "; ".join(d.describe() for d in candidates)
            raise DisplayError(f"More than one external display. Set screen to one of: {names}")
        screen = candidates[0]
    elif re.fullmatch(r"\d+", wanted):
        matches = [d for d in displays if d.index == int(wanted)]
        if not matches:
            raise DisplayError(
                f"screen is {wanted}, but Windows only sees {len(displays)} display(s). "
                "Is that display on and connected?"
            )
        screen = matches[0]
    else:
        matches = [d for d in displays if wanted.lower() in d.name.lower()]
        if not matches:
            seen = ", ".join(d.name for d in displays) or "none"
            raise DisplayError(f"No display is called '{wanted}'. Windows sees: {seen}.")
        if len(matches) > 1:
            raise DisplayError(f"'{wanted}' matches more than one display. Use its number instead.")
        screen = matches[0]

    if screen.duplicated and not screen.internal:
        raise DisplayError(
            "Windows is showing the same picture on the laptop and the TV. "
            "Press Win+P and choose Extend."
        )
    return screen
