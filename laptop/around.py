"""What the ring shows next to its cards: the laptop's battery, the Wi-Fi and what is playing."""

import ctypes
import time
import uuid
from ctypes import wintypes

WLAN_CURRENT_CONNECTION = 7
WLAN_CONNECTED = 1
UNKNOWN = 255
MTA = 1
COMPLETED = 1
PLAYING = 4
MEDIA_SESSIONS = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
IID_MEDIA_SESSIONS = "2050c4ee-11a0-57de-aed7-c97c70338245"
IID_ASYNC_INFO = "00000036-0000-0000-c000-000000000046"

PTR, HRESULT = ctypes.c_void_p, ctypes.c_long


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


# --- what is playing ----------------------------------------------------------
#
# Windows tells this only through its newer interface, which Python has no words for.
# So this calls the functions by their place in the tables that Windows hands out.


class _Object:
    """Something that Windows made, and that has to be given back."""

    def __init__(self, address):
        self.address = address

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._function(2, ctypes.c_ulong)(self.address)

    def _function(self, place, result, *arguments):
        table = ctypes.cast(self.address, ctypes.POINTER(ctypes.POINTER(PTR))).contents
        return ctypes.WINFUNCTYPE(result, PTR, *arguments)(table[place])

    def ask(self, place, kind=PTR):
        """Call a function that takes nothing and gives one value."""
        value = kind()
        _check(self._function(place, HRESULT, PTR)(self.address, ctypes.byref(value)))
        return value.value

    def view_as(self, interface):
        value = PTR()
        given = ctypes.create_string_buffer(uuid.UUID(interface).bytes_le, 16)
        _check(self._function(0, HRESULT, PTR, PTR)(self.address, given, ctypes.byref(value)))
        return _Object(value.value)

    def get(self, place):
        address = self.ask(place)
        return _Object(address) if address else None

    def wait_for(self, place, seconds):
        """Call a function that answers later, and wait for that."""
        with self.get(place) as call, call.view_as(IID_ASYNC_INFO) as progress:
            until = time.monotonic() + seconds
            while (status := progress.ask(7, ctypes.c_int)) != COMPLETED:
                if status or time.monotonic() > until:
                    raise OSError("Windows did not answer")
                time.sleep(0.01)
            return call.get(8)

    def text(self, place):
        value = self.ask(place)
        length = ctypes.c_uint32()
        try:
            address = _combase().WindowsGetStringRawBuffer(value, ctypes.byref(length))
            return ctypes.wstring_at(address, length.value) if length.value else ""
        finally:
            _combase().WindowsDeleteString(value)


def _check(result):
    if result < 0:
        raise OSError(f"Windows refused ({result & 0xFFFFFFFF:08x})")


def _combase():
    library = ctypes.windll.combase
    library.WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(PTR)]
    library.WindowsDeleteString.argtypes = [PTR]
    library.WindowsGetStringRawBuffer.argtypes = [PTR, ctypes.POINTER(ctypes.c_uint32)]
    library.WindowsGetStringRawBuffer.restype = PTR
    library.RoGetActivationFactory.argtypes = [PTR, PTR, ctypes.POINTER(PTR)]
    library.RoGetActivationFactory.restype = HRESULT
    library.RoInitialize.restype = HRESULT
    return library


def playing(seconds=1.0):
    """The title of the music or video that is playing now, or None."""
    windows = _combase()
    joined = windows.RoInitialize(MTA)
    name, factory = PTR(), PTR()
    try:
        windows.WindowsCreateString(MEDIA_SESSIONS, len(MEDIA_SESSIONS), ctypes.byref(name))
        given = ctypes.create_string_buffer(uuid.UUID(IID_MEDIA_SESSIONS).bytes_le, 16)
        _check(windows.RoGetActivationFactory(name, given, ctypes.byref(factory)))
        with _Object(factory.value) as sessions, sessions.wait_for(6, seconds) as manager:
            session = manager.get(6)
            if session is None:
                return None
            with session:
                with session.get(9) as state:
                    if state.ask(7, ctypes.c_int) != PLAYING:
                        return None
                with session.wait_for(7, seconds) as about:
                    return about.text(6).strip() or None
    except OSError:
        return None  # it is only a decoration
    finally:
        windows.WindowsDeleteString(name)
        if joined >= 0:
            windows.RoUninitialize()
