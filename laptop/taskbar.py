"""Gives a window its own button in the taskbar. Without this, a window of Edge has Edge's name
there, and pinning it would pin a page that is gone the next day."""

import ctypes
import uuid
from ctypes import wintypes

PTR, HRESULT = ctypes.c_void_p, ctypes.c_long
IID_PROPERTY_STORE = "886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"
APP_USER_MODEL = "9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, ID = 2, 3, 4, 5
VT_LPWSTR = 31


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("group", ctypes.c_byte * 16), ("number", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("text", wintypes.LPCWSTR), ("rest", PTR)]


def own_button(hwnd, name, command, icon):
    """Returns whether Windows took it. If not, the window works all the same."""
    shell = ctypes.WinDLL("shell32")
    shell.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, PTR, ctypes.POINTER(PTR)]
    shell.SHGetPropertyStoreForWindow.restype = HRESULT
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    store = PTR()
    if shell.SHGetPropertyStoreForWindow(hwnd, uuid.UUID(IID_PROPERTY_STORE).bytes_le, ctypes.byref(store)) < 0:
        return False
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(PTR))).contents
    set_value = ctypes.WINFUNCTYPE(HRESULT, PTR, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(table[6])
    try:
        # The ID comes last: that is when the taskbar looks at the others.
        return all(set_value(store, ctypes.byref(_key(number)), ctypes.byref(PROPVARIANT(VT_LPWSTR, text=value))) >= 0
                   for number, value in ((RELAUNCH_COMMAND, command), (RELAUNCH_NAME, name),
                                         (RELAUNCH_ICON, f"{icon},0"), (ID, "azurecj.flickCast")))
    finally:
        ctypes.WINFUNCTYPE(wintypes.ULONG, PTR)(table[2])(store)


def _key(number):
    return PROPERTYKEY((ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(APP_USER_MODEL).bytes_le), number)
