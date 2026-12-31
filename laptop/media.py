"""What is playing on the laptop, and skipping in it.

Windows knows this from the players themselves: browsers, Spotify and most others tell it what they
play, and do what it asks. It offers that only through its newer interface, which Python has no words
for. So this calls the functions by their place in the tables that Windows hands out.
"""

import ctypes
import logging
import time
import uuid
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass

import desktop

log = logging.getLogger("flickcast.media")

MTA = 1
COMPLETED = 1
CHANGING, PLAYING, PAUSED = 2, 4, 5
MEDIA_SESSIONS = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
IID_MEDIA_SESSIONS = "2050c4ee-11a0-57de-aed7-c97c70338245"
IID_ASYNC_INFO = "00000036-0000-0000-c000-000000000046"
NEXT, PREVIOUS, SEEK = 16, 17, 24  # their places in the table of a session
TICKS = 10_000_000  # Windows counts time in these, per second, and since 1601
SINCE_1601 = 11_644_473_600

STEP = 10  # seconds that a flick skips in a film
SONG = 600  # shorter than this many seconds, and with others before and after it, it is a song
DAY = 86_400  # something that never ends, such as a live stream, can say that it is years long

PTR, HRESULT = ctypes.c_void_p, ctypes.c_long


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

    def wait_for(self, place, seconds, *numbers, kind=PTR):
        """Call a function that answers later, and wait for that."""
        call = PTR()
        ask = self._function(place, HRESULT, *[ctypes.c_int64] * len(numbers), PTR)
        _check(ask(self.address, *numbers, ctypes.byref(call)))
        with _Object(call.value) as call, call.view_as(IID_ASYNC_INFO) as progress:
            until = time.monotonic() + seconds
            while (status := progress.ask(7, ctypes.c_int)) != COMPLETED:
                if status or time.monotonic() > until:
                    raise OSError("Windows did not answer")
                time.sleep(0.005)
            return call.get(8) if kind is PTR else call.ask(8, kind)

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


@contextmanager
def _current(seconds=1.0):
    """The player that Windows would control now, or None. One that plays goes before a paused one."""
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
                yield None
            else:
                with session:
                    yield session
    finally:
        windows.WindowsDeleteString(name)
        if joined >= 0:
            windows.RoUninitialize()


def playing(seconds=1.0):
    """The title of the music or video that is playing now, or None."""
    try:
        with _current(seconds) as session:
            if session is None:
                return None
            with session.get(9) as state:
                if state.ask(7, ctypes.c_int) != PLAYING:
                    return None
            return _name(session, seconds)[0] or None
    except OSError:
        return None  # it is only a decoration


def _name(session, seconds=1.0):
    with session.wait_for(7, seconds) as about:
        return about.text(6).strip(), about.text(9).strip()


def name():
    """Title and artist of what plays now. Both can be empty, also while a player loads the next song:
    Windows then names one that was paused long ago."""
    try:
        with _current() as session:
            if session is None:
                return "", ""
            with session.get(9) as info:
                if info.ask(7, ctypes.c_int) not in (CHANGING, PLAYING):
                    return "", ""
            return _name(session)
    except OSError:
        return "", ""


@dataclass
class Now:
    """What plays now, as its player tells it, and how far a flick has moved it."""

    length: float = 0.0  # in seconds, or 0 if it isn't known or never ends
    at: float = 0.0
    seek: bool = False  # what its player lets others do
    next: bool = False
    previous: bool = False
    window: str = ""  # the title of the window in front, if it plays in that one
    start: float = 0.0  # where its player begins to count
    moved: int = 0
    name: tuple = ("", "")  # title and artist, before the flick, for a song

    @property
    def kind(self):
        """"film": a flick skips a few seconds. "song": it goes to another one. None: it can't skip."""
        # A list there can hold anything, and leaving a short video by mistake would lose the place.
        videos = "YouTube" in self.window and "YouTube Music" not in self.window
        if self.next and self.previous and self.length < SONG and not videos:
            return "song"
        return "film" if self.seek and self.length else None


def _look(session, title, program):
    """Returns None if it is paused somewhere behind the window in front, which nobody would think of."""
    own = bool(program) and program.lower() in session.text(6).lower()
    with session.get(9) as info:
        state, speed = info.ask(7, ctypes.c_int), 1.0
        if state not in (CHANGING, PLAYING) and not (own and state == PAUSED):
            return None
        if given := info.get(10):
            with given:
                speed = given.ask(6, ctypes.c_double)
        with info.get(6) as can:
            following, previous, seek = (bool(can.ask(place, ctypes.c_ubyte)) for place in (12, 13, 20))
    with session.get(8) as line:
        start, end, at, told = (line.ask(place, ctypes.c_int64) / TICKS for place in (6, 7, 10, 11))
    length = end - start if 0 < end - start < DAY else 0.0
    if state != PAUSED:  # a player tells where it is only now and then
        at += (time.time() + SINCE_1601 - told) * speed
    return Now(length, max(0.0, min(length, at - start)), seek, following, previous, title if own else "", start)


def look(title="", program=""):
    """What a flick could skip in now, or None. title, program: of the window in front, such as "msedge"."""
    try:
        with _current() as session:
            return session and _look(session, title, program)
    except OSError as err:
        log.info("No answer about what is playing: %s", err)
        return None


def skip(way, title="", program=""):
    """Skip on (way 1) or back (-1) in what plays. Returns what that was, or None if nothing could skip."""
    try:
        with _current() as session:
            now = session and _look(session, title, program)
            if not now or not now.kind:
                return None
            if now.kind == "song":
                now.name = _name(session)
                done = session.wait_for(NEXT if way > 0 else PREVIOUS, 1, kind=ctypes.c_ubyte)
                return now if done else None
            goal = min(now.at + STEP, max(now.at, now.length - 1)) if way > 0 else max(now.at - STEP, 0.0)
            now.moved = round(goal - now.at)
            if not now.moved:
                return now  # it is at its end already, or at its start
            if "Netflix" in now.window:  # its player breaks when anyone else moves it, but has keys for this
                done = desktop.press_arrow(right=way > 0)
            else:
                done = session.wait_for(SEEK, 1, round((now.start + goal) * TICKS), kind=ctypes.c_ubyte)
            now.at = goal
            return now if done else None
    except OSError as err:
        log.info("The player did not skip: %s", err)
        return None
