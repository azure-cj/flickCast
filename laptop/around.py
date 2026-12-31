"""What the ring shows next to its cards: the laptop's battery and the Wi-Fi. media.py knows what is playing."""

import ctypes
from ctypes import wintypes

WLAN_CURRENT_CONNECTION = 7
WLAN_CONNECTED = 1
UNKNOWN = 255

PTR = ctypes.c_void_p


class POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class INTERFACE_INFO(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_byte * 16), ("description", wintypes.WCHAR * 256), ("state", wintypes.DWORD)]


class CONNECTION(ctypes.Structure):  # the beginning of WLAN_CONNECTION_ATTRIBUTES
    _fields_ = [("state", wintypes.DWORD), ("mode", wintypes.DWORD), ("profile", wintypes.WCHAR * 256)]


def battery():
    """The laptop's battery in percent, or None without one."""
    status = POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    return None if status.BatteryLifePercent == UNKNOWN else status.BatteryLifePercent


def wifi():
    """The name of the Wi-Fi, or None. Windows keeps it to itself when its location setting is off."""
    try:
        wlan = ctypes.WinDLL("wlanapi")
    except OSError:
        return None  # a version of Windows without Wi-Fi
    wlan.WlanFreeMemory.argtypes = [PTR]
    wlan.WlanCloseHandle.argtypes = [wintypes.HANDLE, PTR]
    wlan.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, PTR, ctypes.POINTER(PTR)]
    wlan.WlanQueryInterface.argtypes = [wintypes.HANDLE, PTR, wintypes.DWORD, PTR, PTR, ctypes.POINTER(PTR), PTR]
    handle, version, found = wintypes.HANDLE(), wintypes.DWORD(), PTR()
    if wlan.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return None
    try:
        if wlan.WlanEnumInterfaces(handle, None, ctypes.byref(found)):
            return None
        count = wintypes.DWORD.from_address(found.value).value
        for card in (INTERFACE_INFO * count).from_address(found.value + 8):
            size, answer = wintypes.DWORD(), PTR()
            if card.state != WLAN_CONNECTED or wlan.WlanQueryInterface(
                    handle, ctypes.byref(card.guid), WLAN_CURRENT_CONNECTION, None, ctypes.byref(size),
                    ctypes.byref(answer), None):
                continue
            name = CONNECTION.from_address(answer.value).profile
            wlan.WlanFreeMemory(answer)
            return name
        return None
    finally:
        if found:
            wlan.WlanFreeMemory(found)
        wlan.WlanCloseHandle(handle, None)
