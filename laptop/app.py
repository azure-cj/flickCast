r"""flickCast's app for the laptop: a window that turns flickCast on and off, and shows what is connected.

    pythonw laptop\app.py

Closing the window leaves flickCast on or off, as it was. Like the ring, the window is Edge
showing a page of our own.
"""

import ctypes
import json
import logging
import logging.handlers
import re
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from ctypes import wintypes
from pathlib import Path

import devices
import displays
import listener
import local
import page
import taskbar
from adb import Adb, AdbError
from desktop import activate, bring_to_front, wait_until
from settings import DEFAULT_CONFIG, ConfigError, number, require_token
from switch import OFF, ON, TAKEN, Switch, SwitchError

log = logging.getLogger("flickcast.app")

TITLE = "flickCast"
SIZE = 460, 696
SW_SHOWNORMAL, SW_SHOWNOACTIVATE, SW_RESTORE = 1, 4, 9
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 1, 2, 4, 0x10
SPI_GETWORKAREA = 0x30
MB_ICONERROR = 0x10
ALREADY_EXISTS = 183
WM_CLOSE = 0x10
FILES = {"": ("app.html", "text/html; charset=utf-8"), "app.css": ("app.css", "text/css; charset=utf-8"),
         "app.js": ("app.js", "text/javascript; charset=utf-8"), "saira.ttf": ("saira.ttf", "font/ttf"),
         "icon.svg": ("icon.svg", "image/svg+xml")}
ICON = page.FOLDER.parent / "flickCast.ico"
LOOKS = ("windows", "light", "dark")  # the first one: as light or dark as Windows

NOT_PAIRED = r"No phone is paired yet. Plug it in by USB and run: python laptop\listener.py pair"
NOT_INSTALLED = r"flickCast isn't set up on this laptop yet. Run: powershell -ExecutionPolicy Bypass -File laptop\install.ps1"

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_visitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_visitor, wintypes.LPARAM]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.IsWindow.argtypes = _user32.IsIconic.argtypes = _user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
_user32.GetWindowPlacement.argtypes = _user32.SetWindowPlacement.argtypes = [wintypes.HWND, ctypes.c_void_p]
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


# --- what the window shows, and what its buttons do ---------------------------


class App:
    """Looks at everything again and again, and keeps what the page shows in "shown"."""

    def __init__(self, config=DEFAULT_CONFIG, log_file=listener.LOG_DIR / "listener.log", make_switch=Switch,
                 make_adb=listener.build_adb, find_displays=displays.list_displays):
        self.config, self.log_file = config, log_file
        # Not in config.ini, which holds the token: with every change there, everything is read again.
        self.look_file = config.with_name("look.txt")
        self.make_switch, self.make_adb, self.find_displays = make_switch, make_adb, find_displays
        self.shown = {"power": "looking", "line": "", "phones": None, "screens": [], "busy": "", "says": "", "fine": True,
                      "look": self._saved_look()}
        self.version = 0
        self.asleep = lambda: False  # whether nobody can see the window
        self._news = threading.Condition()
        self._link = threading.Lock()  # only one at a time may connect to the phone
        self._order = threading.Lock()
        self._read = None  # when config.ini was changed last, once it has been read
        self._name = ""
        self._adb_stays = True  # until it turns out that adb runs only for flickCast
        self.switch = self.adb = self.parser = None
        self.starts_at_login = False

    def show(self, **changes):
        with self._news:
            if any(self.shown[key] != value for key, value in changes.items()):
                self.shown = {**self.shown, **changes}
                self.version += 1
                self._news.notify_all()

    def wait(self, after, seconds=20):
        """What to show, as soon as it is no longer what the page has."""
        with self._news:
            self._news.wait_for(lambda: self.version != after, seconds)
            return {"version": self.version, **self.shown}

    def start(self):
        for look, pause in ((self.look_at_power, 1), (self.look_at_screens, 2), (self.look_at_phones, 5)):
            threading.Thread(target=self._keep_looking, args=(look, pause), daemon=True).start()

    def _keep_looking(self, look, pause):
        while True:
            too_soon = False
            if not self.asleep():
                try:
                    too_soon = look() is False
                except Exception:  # one bad look must not end all others
                    log.exception("%s failed", look.__name__)
            time.sleep(0.2 if too_soon else pause)

    # --- looking ---

    def read_settings(self):
        """config.ini can change while the window is open, by pairing again for example."""
        try:
            changed = self.config.stat().st_mtime_ns
        except OSError:
            changed = 0
        with self._news:
            if changed == self._read:
                return self.switch is not None
            self._read, self.switch, self.adb = changed, None, None
            try:
                self.parser = listener.load(self.config)
                if not self.parser.get("laptop", "phone_serial", fallback="").strip():
                    raise ConfigError(NOT_PAIRED)
                self.adb = self.make_adb(self.parser)
                switch = self.make_switch(int(number(self.parser, "shared", "port", 8765)), require_token(self.parser), self.log_file)
                at_login = switch.installed()
                if at_login is None:
                    raise ConfigError(NOT_INSTALLED)
                self.starts_at_login, self.switch = at_login, switch
            except ConfigError as err:
                problem = str(err)
            else:
                problem = ""
        if problem:
            self._read = None  # look again next time: installing doesn't change config.ini
            self.show(power="unset", line=problem, phones=[])
            return False
        return True

    def look_at_power(self):
        if not self.read_settings() or self._order.locked():
            return
        power = self.switch.look()
        if self.shown["power"] == "looking" and power == ON:
            self._adb_stays = False
        if not self._order.locked():
            self._show_power(power)

    def _show_power(self, power):
        if power == TAKEN:
            line = f"Another program uses port {self.switch.port}, which flickCast needs."
        elif power == ON:
            ring = self.parser.get("laptop", "flick_opens", fallback="ring").strip().lower() != "phone"
            line = f"Flick your phone forward to {'open the ring' if ring else 'show it here'}."
        else:
            line = "It starts by itself when you log in again." if self.starts_at_login else "Flicks do nothing until you turn it on."
        self.show(power=OFF if power == TAKEN else power, line=line)

    def look_at_screens(self):
        wanted = self.parser.get("laptop", "screen", fallback="laptop") if self.parser else "laptop"
        try:
            shown = self.find_displays()
        except displays.DisplayError:
            return  # a locked laptop says nothing about its monitors
        self.show(screens=[device.for_page() for device in devices.screens(shown, wanted)])

    def look_at_phones(self):
        adb = self.adb
        if not adb or self.shown["power"] not in (ON, OFF):
            return False
        with self._link:
            if not Adb.server_runs():  # then the next line starts it
                self._adb_stays = False
            # While flickCast is on, connecting is up to the listener: doing it here would end an open mirror.
            found = devices.phones(adb, self._name, may_connect=self.shown["power"] == OFF and not self._order.locked())
        if found[0].battery is not None:
            self._name = found[0].name
        if adb is self.adb:
            self.show(phones=[device.for_page() for device in found])

    # --- light or dark ---

    def _saved_look(self):
        try:
            look = self.look_file.read_text("utf-8").strip()
        except (OSError, UnicodeDecodeError):
            look = ""
        return look if look in LOOKS else LOOKS[0]

    def choose_look(self, look):
        if look not in LOOKS:
            return
        self.show(look=look)
        try:
            self.look_file.write_text(look, "utf-8")
        except OSError as err:
            log.warning("The look will be forgotten: %s", err)

    # --- the buttons ---

    def order(self, do):
        """Do 'on', 'off' or 'check', unless something else is still being done."""
        work = {"on": self._turn_on, "off": self._turn_off, "check": self._check}.get(do)
        if not work or not self.switch or not self._order.acquire(blocking=False):
            return None
        self.show(busy=do, says="", fine=True)
        thread = threading.Thread(target=self._carry_out, args=(do, work), daemon=True)
        thread.start()
        return thread

    def _carry_out(self, do, work):
        said, fine = "", True
        try:
            said = work() or ""
        except (SwitchError, AdbError, displays.DisplayError, ConfigError) as err:
            said, fine = str(err), False
        except Exception:
            log.exception("%s failed", do)
            said, fine = r"Something unexpected went wrong. logs\app.log has the details.", False
        power = self.switch.look() if self.switch else OFF
        self._order.release()
        self._show_power(power)
        self.show(busy="", says=said, fine=fine)
        if not fine:
            log.warning("%s: %s", do, said)

    def _turn_on(self):
        self.switch.turn_on()

    def _turn_off(self):
        self.switch.turn_off()

    def _check(self):
        """Try everything that a flick needs, without showing anything."""
        answer = self.switch.ask("GET", "/check", 60)
        if answer is None:
            displays.pick_screen(self.find_displays(), self.parser.get("laptop", "screen", fallback="laptop"))
            with self._link:
                self.adb.ensure_connected()
            said = "The phone and the screen are ready. Turn flickCast on to use them."
        elif answer[0] == 200:
            said = "Everything works. Flick forward to start."
        elif answer[0] == 403:
            raise SwitchError("The settings were changed. Turn flickCast off and on again to use them.")
        else:
            raise SwitchError(answer[1].get("message") or "flickCast didn't answer. Turn it off and on again.")
        self.look_at_phones()
        return said

    def end(self):
        """The window was closed. Leave nothing behind that wasn't there before, unless flickCast is on."""
        self._order.acquire(timeout=30)  # turning off can take a moment, and has to be finished
        self._link.acquire(timeout=30)  # never given back, or another look at the phone would start adb again
        adb, switch = self.adb, self.switch
        if adb and not self._adb_stays and (switch is None or switch.look() == OFF) and Adb.server_runs():
            adb.run("kill-server")


# --- the window ----------------------------------------------------------------


class _Handler(local.Handler):
    def do_GET(self):
        name = self.name()
        if name is None:
            return
        if name in FILES:
            file, kind = FILES[name]
            content = (page.FOLDER / file).read_bytes()
            if not name:  # or it would start in the look of Windows and then change
                content = content.replace(b'data-look="windows"', f'data-look="{self.server.app.shown["look"]}"'.encode(), 1)
            self.answer(content, kind)
        elif after := re.fullmatch(r"state\?after=(-?\d{1,9})", name):
            self.answer(json.dumps(self.server.app.wait(int(after.group(1)))).encode(), "application/json")
        else:
            self.send_error(404)

    def do_POST(self):
        name = self.name()
        if name is None:
            return
        app = self.server.app
        do = {"order": app.order, "look": app.choose_look}.get(name)
        if not do:
            self.send_error(404)
            return
        do(self.body().decode("utf-8", "replace"))
        self.done()


class _Server(local.Server):
    def __init__(self, app):
        self.app = app
        super().__init__(_Handler)


def find_window(belongs):
    """Our window, in the Edge that belongs() picks by its process."""
    found = []

    def visit(hwnd, _):
        text = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, text, 64)
        if text.value == page.WINDOW_CLASS and _user32.IsWindowVisible(hwnd):
            _user32.GetWindowTextW(hwnd, text, 64)
            if text.value == TITLE and belongs(page.process_of(hwnd)):
                found.append(hwnd)
        return True

    _user32.EnumWindows(_visitor(visit), 0)
    return found[0] if found else None


def is_light(look):
    if look != LOOKS[0]:
        return look == "light"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] != 0
    except OSError:
        return True


def open_window(url, profiles, look=LOOKS[0], where=None, wanted=lambda edge: True, timeout=20):
    """Returns (Edge, its window). Each look has its own profiles, because the frame's colour is a setting of Edge."""
    size = [round(length * scale()) for length in SIZE]
    area = wintypes.RECT()
    _user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(area), 0)  # the main screen without the taskbar
    size[1] = min(size[1], area.bottom - area.top)
    x, y = where or ((area.left + area.right - size[0]) // 2, (area.top + area.bottom - size[1]) // 2)
    for folder in (profiles / f"{look}-1", profiles / f"{look}-2"):  # after closing, Edge can keep its folder for some seconds
        settings = folder / "Default" / "Preferences"
        if not settings.exists():
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(json.dumps({"browser": {"theme": {"color_scheme2": LOOKS.index(look)}}}), "utf-8")
        proc = subprocess.Popen(
            [page.find_edge(), f"--user-data-dir={folder}", *page.ONLY_OUR_PAGE, f"--app={url}",
             # Edge counts in units that grow with the screen's scale.
             f"--window-position={round(x / scale())},{round(y / scale())}", f"--window-size={SIZE[0]},{round(size[1] / scale())}",
             "--disable-features=Translate,msHubApps,msEdgeSidebarV2,msImplicitSignin"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page.end_with_us(proc)
        wait_until(lambda: proc.poll() is not None or find_window(lambda pid: pid == proc.pid) or not wanted(proc), timeout)
        if not wanted(proc):
            proc.kill()
            raise page.PageError("It was closed meanwhile.")
        window = find_window(lambda pid: pid == proc.pid)
        if window:
            _user32.SetWindowPos(window, None, x, y, *size, SWP_NOZORDER | SWP_NOACTIVATE)
            return proc, window
        if proc.poll() is None:
            proc.kill()
            raise page.PageError(f"Edge opened no window within {timeout:g} seconds.")
    raise page.PageError("Edge ended without opening a window.")


def change_frame(window, url, profiles, look):
    """Edge reads the frame's colour only when it starts, so a new window takes the place of this one.
    Returns the new one, or None if it didn't open."""
    place = (wintypes.UINT * 11)(44)  # a WINDOWPLACEMENT, which starts with its size
    area = wintypes.RECT()
    _user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(area))
    in_use = window

    def wanted(edge):
        """Edge takes the keyboard for a new window, but by now someone may be typing in another one."""
        nonlocal in_use
        now = _user32.GetForegroundWindow()
        if page.process_of(now) != edge.pid:
            in_use = now or in_use
        elif in_use != window:
            activate(in_use)
        return _user32.IsWindow(window)

    try:
        _, new = open_window(url, profiles, look, (area.left, area.top), wanted)
    except (page.PageError, OSError) as err:
        log.warning("The window keeps its frame: %s", err)
        return None
    in_front = in_use == window
    if _user32.GetWindowPlacement(window, place):
        if place[2] == SW_SHOWNORMAL and not in_front:
            place[2] = SW_SHOWNOACTIVATE
        _user32.SetWindowPlacement(new, place)
    dress(new)
    if in_front:
        bring_to_front(new)
    else:
        _user32.SetWindowPos(new, window, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)  # right behind the old one
        activate(in_use)
    _user32.PostMessageW(window, WM_CLOSE, 0, 0)
    return new


def dress(window):
    taskbar.own_button(window, TITLE, f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).resolve()}"', ICON)


def scale():
    return _user32.GetDpiForSystem() / 96


def setup_logging():
    listener.LOG_DIR.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", handlers=[
        logging.handlers.RotatingFileHandler(listener.LOG_DIR / "app.log", maxBytes=200_000, backupCount=1, encoding="utf-8")])


def main():
    displays.use_physical_pixels()
    mutex = _kernel32.CreateMutexW(None, False, r"Local\flickCast app")
    if ctypes.get_last_error() == ALREADY_EXISTS:
        window = find_window(lambda pid: True)
        if window:
            if _user32.IsIconic(window):
                _user32.ShowWindow(window, SW_RESTORE)
            bring_to_front(window)
        return 0
    setup_logging()
    app = App()
    server = _Server(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.start()
    profiles, look = Path(tempfile.gettempdir()) / "flickCast-app", app.shown["look"]
    try:
        _, window = open_window(server.url, profiles, look)
    except (page.PageError, OSError) as err:
        log.error("%s", err)
        _user32.MessageBoxW(None, f"flickCast could not open its window. {err}", TITLE, MB_ICONERROR)
        return 1
    dress(window)
    bring_to_front(window)
    app.asleep = lambda: bool(_user32.IsIconic(window))
    framed, again = look, 0  # the look that the window was opened for
    while _user32.IsWindow(window):
        time.sleep(0.2)
        look = app.shown["look"]
        # Not only after a choice: Windows can change too, and the frame may not follow it.
        if look != framed and is_light(look) != is_light(framed) and time.monotonic() > again:
            new = change_frame(window, server.url, profiles, look)
            if new:
                window, framed = new, look
            else:
                again = time.monotonic() + 60
    _kernel32.CloseHandle(mutex)  # the next one can open while this one tidies up
    app.end()
    return 0


if __name__ == "__main__":
    sys.exit(main())
