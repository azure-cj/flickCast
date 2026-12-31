"""flickCast listener: turns a flick on the phone into a mirror on the laptop or a TV.

    python listener.py init       create config.ini with a random token
    python listener.py pair       set up wireless adb, phone on a USB cable
    python listener.py displays   show the monitors and which one it uses
    python listener.py check      test the screen and phone without starting anything
    python listener.py phone-log  show what the app on the phone saw and did
    python listener.py serve      wait for flicks (what runs at login)
"""

import argparse
import hmac
import json
import logging
import logging.handlers
import os
import re
import secrets
import shlex
import shutil
import socket
import socketserver
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl

import displays
from adb import Adb, AdbError
from desktop import ListError, WindowList
from look import is_light, look_file, read_look
from page import Page, PageError
from player import Player, PlayerError
from ring import Around, Ring
from settings import (
    DEFAULT_CONFIG, EXAMPLE_CONFIG, ROOT, ConfigError,
    number, read_config, require_ip, require_token, set_config_value,
)
from skips import Skips

LOG_DIR = ROOT / "logs"
APP = "io.github.azurecj.flickcast"
RING_PAUSE = 0.4  # shortest time between two flicks forward while the ring is open
APP_DOWNLOAD = "https://github.com/azure-cj/flickCast/releases/latest"

log = logging.getLogger("flickcast")


def proof(token, nonce):
    """Shows that both sides know the token, without sending it. Laptop.kt does the same."""
    return hmac.new(token.encode(), f"flickcast:{nonce}".encode(), "sha256").hexdigest()


class ToggleError(Exception):
    """A request that was understood but not carried out."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# --- config -----------------------------------------------------------------


def load(path):
    return read_config(path, "Run: python laptop/listener.py init")


def find_program(name, configured):
    if configured:
        path = Path(os.path.expandvars(configured))
        if not path.is_file():
            raise ConfigError(f"{name}_path in config.ini points at a missing file: {path}")
        return str(path)
    # winget's folder first: PATH may still be stale right after installing, and
    # scrcpy must run with the adb it shipped with.
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    installed = sorted(
        packages.glob(f"Genymobile.scrcpy_*/**/{name}.exe"), key=lambda p: p.stat().st_mtime
    )
    if installed:
        return str(installed[-1])
    on_path = shutil.which(name)
    if on_path:
        return on_path
    raise ConfigError(f"{name} was not found. Install it with: winget install Genymobile.scrcpy")


def build_adb(parser):
    return Adb(
        [find_program("adb", parser.get("laptop", "adb_path", fallback="").strip())],
        require_ip(parser, "phone_ip"),
        int(number(parser, "laptop", "adb_port", 5555)),
        parser.get("laptop", "phone_serial", fallback="").strip(),
    )


# --- toggling ---------------------------------------------------------------


class Caster:
    def __init__(self, adb, player, screen="laptop", require_screen_on=True,
                 cooldown=2.0, start_timeout=12.0, find_displays=displays.list_displays,
                 windows=None, ring=None):
        self.adb = adb
        self.player = player
        self.screen = screen
        self.require_screen_on = require_screen_on
        self.cooldown = cooldown
        self.start_timeout = start_timeout
        self.find_displays = find_displays
        self.windows = windows or WindowList()
        self.ring = ring  # None: a flick shows the phone right away
        if ring:
            ring.page.on_key = self.on_key
            ring.on_end = self._ring_was_closed
            ring.mirror = lambda: player.hwnd
        self._lock = threading.Lock()  # one flick at a time; a second one is refused
        self._adb_lock = threading.Lock()  # a flick waits for the background check
        self._last_change = float("-inf")
        self.screen_check_seconds = 2.0
        self.dark_check_seconds = 1.0
        self._session = 0
        self._page_problem = None

    @property
    def state(self):
        return "playing" if self.choosing or self.player.is_running() else "stopped"

    @property
    def choosing(self):
        """Whether flicks go to the ring."""
        if not self.ring or not self.ring.is_open:
            return False
        # The mirror can end by itself or be closed on the laptop, and then the ring around it is over too.
        return self.ring.mode == "ring" or self.ring.front.kind != "phone" or self._lock.locked() or self.player.is_running()

    def handle(self, action, from_phone=True, by_hand=False, wish=()):
        """Do 'toggle', 'start' or 'stop' and return a message for the phone.
        by_hand: someone at the laptop asks for it, so the phone doesn't matter.
        wish: what to open, as set in the app: opens=phone for no ring, windows=no or facts=no for less in it."""
        choosing = self.choosing  # before the lock, which counts as being busy with it
        if not self._lock.acquire(blocking=False):
            raise ToggleError(409, "Still working on the last flick.")
        try:
            pause = min(self.cooldown, RING_PAUSE) if choosing else self.cooldown
            wait = self._last_change + pause - time.monotonic()
            if wait > 0:
                raise ToggleError(429, f"Too soon, wait {wait:.1f} s.")
            if self.ring and not choosing:
                self.ring.close()
            running = choosing or self.player.is_running()
            if action == "toggle":
                action = "choose" if choosing else "stop" if running else "start"
            if action == "choose":
                message = self._choose(from_phone)
            elif action == "start":
                if running:
                    return "Already showing."
                message = self._start(from_phone, dict(wish))
            else:
                if not running:
                    return "Already stopped."
                message = self._stop(by_hand)
            self._last_change = time.monotonic()
            return message
        finally:
            self._lock.release()

    def move(self, forward):
        """Turn the ring, skip in what plays while a window fills the screen, or go through the
        laptop's windows while only the phone is showing."""
        if self._lock.locked():
            raise ToggleError(409, "Still working on the last flick.")
        if self.choosing:
            if self.ring.shows_a_window:
                self._follow_the_screen()
                try:
                    return self.ring.skip(1 if forward else -1)
                except LookupError as err:
                    raise ToggleError(409, str(err)) from err
            if self.ring.mode != "ring":
                raise ToggleError(409, "Flick forward first, to go back to the ring.")
            self.ring.turn(1 if forward else -1)
            return "Next card." if forward else "Previous card."
        if not self.player.is_running():
            raise ToggleError(409, "The phone is not showing on the laptop.")
        try:
            self.windows.move(forward)
        except ListError as err:
            raise ToggleError(502, str(err)) from err
        return "Next window." if forward else "Previous window."

    def check(self, from_phone):
        """Try everything that a start needs, without showing anything."""
        try:
            displays.pick_screen(self.find_displays(), self.screen)
            with self._adb_lock:
                # Reconnecting would end an open mirror, and that one already shows that adb works.
                if not self.player.is_running():
                    self.adb.ensure_connected(phone_is_here=from_phone)
            if self.ring:
                self.ring.page.start()
        except PageError as err:
            log.warning("%s A flick shows the phone right away.", err)
        except (displays.DisplayError, AdbError) as err:
            raise ToggleError(502, str(err)) from err
        return "The laptop can show this phone."

    def _start(self, from_phone, wish):
        if self.ring and wish.get("opens") != "phone":
            try:
                return self._open_ring(from_phone, wish)
            except PageError as err:
                log.warning("%s Showing the phone instead.", err)
        return self._show_phone(from_phone)

    def _open_ring(self, from_phone, wish):
        try:
            screen = displays.pick_screen(self.find_displays(), self.screen)
        except displays.DisplayError as err:
            raise ToggleError(502, str(err)) from err
        began = time.monotonic()
        # Both take a moment, so the ring gets ready while the phone is asked.
        with ThreadPoolExecutor(1) as pool:
            self.ring.open(screen, pool.submit(self._refuse_from_a_dark_phone).result,
                           windows=wish.get("windows") != "no", facts=wish.get("facts") != "no")
        self.watch_screen()
        threading.Thread(target=self._look_at_phone, args=(from_phone,), daemon=True).start()
        log.info("Ring with %d cards on %s after %.1f s", len(self.ring.cards), screen.name, time.monotonic() - began)
        return "Flick left or right to choose, then forward to open."

    def _look_at_phone(self, from_phone):
        """While someone chooses: connect to the phone, and put its screen on its card."""
        try:
            with self._adb_lock:
                if self.player.is_running() or self.adb.ensure_connected(phone_is_here=from_phone) != "Awake":
                    return
            picture = self.adb.picture()
            if not picture:
                log.info("The phone gave no picture of its screen")
            self.ring.show_phone(picture)
        except (AdbError, OSError) as err:
            log.info("No picture of the phone: %s", err)  # choosing it will explain that

    def _choose(self, from_phone):
        """A flick forward while the ring is open: open what is in front, or come back from it."""
        ring = self.ring
        self._follow_the_screen()
        if ring.mode == "item":
            try:
                ring.come_back()
            except PageError as err:
                self._end()
                raise ToggleError(502, str(err)) from err
            self._stop_player()
            return "Back to the ring."
        if ring.is_starting:
            ring.hurry()
            return "Skipped the opening screen."
        card = ring.front
        if card.kind == "close":
            ring.close()
            return "Closed."
        if card.kind == "window":
            try:
                ring.show_window()
            except LookupError as err:
                raise ToggleError(409, str(err)) from err
            return f"Opened {card.window.app or 'the window'}."  # the title can be private, and this ends up in logs
        ring.zoom_in(waiting=True)
        try:
            message = self._show_phone(from_phone, covered=True)
        except ToggleError as err:
            ring.come_back(str(err))
            raise
        ring.step_aside()
        if ring.screen.internal:  # on a TV the mirror is always on top
            self.player.focus()
        return message

    def _follow_the_screen(self):
        try:  # closing the lid can have moved it
            self.ring.screen = displays.pick_screen(self.find_displays(), self.screen)
        except displays.DisplayError:
            pass  # a locked laptop says the same as a missing TV, which watch_screen looks after

    def on_key(self, order):
        """What someone does on the laptop itself while the ring is in front."""
        do = order.get("do")
        try:
            if do == "turn":
                if not self._lock.locked() and self.choosing and self.ring.mode == "ring":
                    self.ring.turn(max(-20, min(20, int(order["by"]))))
            elif do in ("forward", "close"):
                log.info("On the laptop: %s", self.handle("toggle" if do == "forward" else "stop", False, by_hand=True))
        except ToggleError as err:
            log.info("On the laptop: %s", err)

    def _ring_was_closed(self):
        log.info("The ring was closed on the laptop")
        self._last_change = time.monotonic()
        self.prepare_ring()

    def prepare_ring(self):
        """Open the ring's window out of sight, so that a flick doesn't have to wait for it."""
        if not self.ring:
            return
        problem = None
        try:
            self.ring.page.start()
        except PageError as err:
            problem = str(err)
        if problem and problem != self._page_problem:  # this is tried again every minute
            log.warning("%s", problem)
        self._page_problem = problem

    def _show_phone(self, from_phone, covered=False):
        began = time.monotonic()
        try:
            screen = displays.pick_screen(self.find_displays(), self.screen)
            with self._adb_lock:
                wakefulness = self.adb.ensure_connected(phone_is_here=from_phone)
            if self.require_screen_on and wakefulness != "Awake":
                raise ToggleError(409, "Ignored: the phone's screen is off.")
            connected = time.monotonic()
            # It takes over from the ring, so what is around it keeps the same colour.
            self.player.start(self.adb.serial, screen, self.start_timeout, covered,
                              background="FFF" if covered and self.ring.light else None)
        except (displays.DisplayError, AdbError, PlayerError) as err:
            raise ToggleError(502, str(err)) from err
        except OSError as err:
            raise ToggleError(502, f"Windows could not start adb or scrcpy: {err}") from err
        self.watch_screen()
        done = time.monotonic()
        log.info("Mirror on %s after %.1f s (adb %.1f s, scrcpy %.1f s)",
                 screen.name, done - began, connected - began, done - connected)
        return f"Now showing on {'the laptop' if screen.internal else screen.name}."

    def watch_screen(self):
        """Keep an eye on the monitor for as long as something is open on it."""
        self._session += 1
        threading.Thread(target=self._stop_if_screen_goes, args=(self._session,), daemon=True).start()

    def _stop_if_screen_goes(self, session):
        """Windows moves windows of a missing monitor to another one. Close it instead."""
        missed = 0
        while missed < 2:  # one bad reading can be the layout changing
            time.sleep(self.screen_check_seconds)
            if self._session != session:
                return
            if self.state == "stopped":
                self._leave_the_ring(session)
                return
            try:
                shown = self.find_displays()
            except displays.DisplayError:
                continue  # a locked laptop says nothing about its monitors
            missed = missed + 1 if self._left_the_screen(shown) else 0
        with self._lock:
            if self._session != session:
                return
            log.warning("The screen was turned off, closing what was on it")
            try:
                self._end()
            except ToggleError as err:
                log.error("%s", err)

    def _leave_the_ring(self, session):
        """The mirror ended by itself, so nobody comes back to the ring, which still holds pictures."""
        if not self.ring or not self.ring.is_open:
            return  # a flick at this moment would be refused for nothing
        with self._lock:
            if self._session == session and not self.player.is_running():
                self.ring.close()

    def _left_the_screen(self, shown):
        try:
            screen = displays.pick_screen(shown, self.screen)
        except displays.DisplayError:
            return True
        if screen.internal:
            return False  # then only the user can have moved it
        rect = self.ring and self.ring.rect() or self.player.window_rect()
        if rect is None:
            return False
        # The TV itself may move: closing the lid makes it the only display. And a
        # minimised window is on no display at all. Neither is a reason to stop.
        x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        return any(
            d.x <= x < d.x + d.width and d.y <= y < d.y + d.height for d in shown if d is not screen
        )

    def _refuse_from_a_dark_phone(self):
        # Only a definite "screen off" counts. If adb can't answer, the flick is
        # still the best sign that someone is there.
        if self.require_screen_on and self.adb.wakefulness(self.dark_check_seconds) in ("Asleep", "Dozing"):
            raise ToggleError(409, "Ignored: the phone's screen is off.")

    def _stop(self, by_hand):
        if not by_hand:
            self._refuse_from_a_dark_phone()
        self.windows.pick()  # or the list would stay open
        self._end()
        return "Stopped."

    def _end(self):
        try:
            self._stop_player()
        finally:
            if self.ring:
                self.ring.close()

    def quit(self, patience=20):
        """Close everything and take no more flicks, because this program is about to end."""
        if not self._lock.acquire(timeout=patience):  # and never give it back
            log.warning("A flick is still being worked on, turning off anyway")
        self._session += 1  # nobody has to watch the screen any more
        self.windows.pick()
        try:
            self._end()
        except ToggleError as err:
            log.error("%s", err)
        if self.ring:
            self.ring.page.stop()

    def _stop_player(self):
        try:
            self.player.stop()
        except PlayerError as err:
            raise ToggleError(502, str(err)) from err

    def keep_connected(self, interval):
        """Reconnect in the background, so a flick doesn't have to wait for it."""
        was_up = None
        while True:
            if not self._lock.locked() and not self.player.is_running():
                try:
                    with self._adb_lock:
                        up = self.adb.refresh()
                except OSError as err:
                    log.warning("adb check failed: %s", err)
                else:
                    if up != was_up:
                        log.info("Phone is %s", "connected" if up else "not reachable over adb")
                    was_up = up
            if not self._lock.locked() and self.state == "stopped":
                self.prepare_ring()  # something may have ended Edge
            time.sleep(interval)


# --- HTTP -------------------------------------------------------------------


UNKNOWN_ADDRESS = "Unknown address. Use /toggle, /start, /stop, /next, /previous, /status or /check."


class Handler(BaseHTTPRequestHandler):
    server_version = "flickCast"
    sys_version = ""
    timeout = 5  # drop clients that connect and send nothing

    def do_POST(self):
        if self.path == "/off":
            self._turn_off()
            return
        caster = self.server.caster
        wish = parse_qsl(self.path.partition("?")[2])
        actions = {name: partial(caster.handle, name, self._from_phone(), wish=wish) for name in ("toggle", "start", "stop")}
        actions["next"] = partial(caster.move, forward=True)
        actions["previous"] = partial(caster.move, forward=False)
        self._do(actions)

    def _from_phone(self):
        return self.client_address[0] == self.server.caster.adb.phone_ip

    def _from_app(self):
        """Whether the app on this laptop is asking. It may look, and turn this off, but not flick."""
        return self.client_address[0] == "127.0.0.1" and self._knows_the_token()

    def _knows_the_token(self):
        given = self.headers.get("Authorization", "")
        return hmac.compare_digest(given.encode("utf-8", "replace"), f"Bearer {self.server.token}".encode())

    def _turn_off(self):
        """Not for the phone: it couldn't turn this on again."""
        if not self._from_app():
            log.warning("Refused %s: only the laptop itself can turn this off", self.client_address[0])
            self._reply(403, False, "Forbidden.", show_state=False)
            return
        log.info("Turned off on the laptop")
        self.server.caster.quit()
        self._reply(200, True, "Turned off.", show_state=False)
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def _do(self, actions):
        """Do what the address asks for, and tell the phone how it went."""
        action = self.path[1:].partition("?")[0]
        if not (action == "check" and self._from_app()) and not self._allowed():
            return
        if action not in actions:
            self._reply(404, False, UNKNOWN_ADDRESS)
            return
        try:
            message = actions[action]()
        except ToggleError as err:
            log.warning("%s: %s", action, err)
            self._reply(err.status, False, str(err))
        except Exception:
            log.exception("%s failed", action)
            self._reply(500, False, "The laptop hit an unexpected error. See logs/listener.log.")
        else:
            log.info("%s: %s", action, message)
            self._reply(200, True, message)

    def do_GET(self):
        if self.path.startswith("/hello?nonce="):
            self._prove(self.path.partition("=")[2])
            return
        if self.path == "/status":  # asked every few seconds, so this one isn't logged
            if self._from_app() or self._allowed():
                self._reply(200, True, "Listener is running.")
            return
        self._do({"check": partial(self.server.caster.check, self._from_phone())})

    def _prove(self, nonce):
        """Show the phone that this is its laptop. It sends the token only after that."""
        if self.client_address[0] not in self.server.allowed_ips:
            log.warning("Refused %s: not the phone", self.client_address[0])
            self._reply(403, False, "Forbidden.", show_state=False)
        elif not re.fullmatch(r"[0-9a-f]{16,64}", nonce):
            self._reply(400, False, "Bad nonce.", show_state=False)
        else:
            self._reply(200, True, "Hello.", show_state=False, proof=proof(self.server.token, nonce))

    def _allowed(self):
        sender = self.client_address[0]
        token_ok = self._knows_the_token()
        if sender not in self.server.allowed_ips:
            if token_ok:
                # Right token, wrong address: almost certainly the phone after
                # its IP changed, so say so instead of failing silently.
                message = (
                    f"This phone is now {sender}, but config.ini on the laptop says "
                    f"{self.server.caster.adb.phone_ip}. Connect it by USB and run pair and install.ps1 again."
                )
                log.warning(message)
                self._reply(403, False, message, show_state=False)
            else:
                log.warning("Refused %s: not the phone", sender)
                self._reply(403, False, "Forbidden.", show_state=False)
            return False
        if not token_ok:
            log.warning("Refused %s: wrong token", sender)
            self._reply(401, False, "Wrong token. It must match on both devices.", show_state=False)
            return False
        return True

    def _reply(self, status, ok, message, show_state=True, **more):
        body = {"ok": ok, "message": message, **more}
        if show_state:
            body["state"] = self.server.caster.state
            if self.server.caster.choosing:
                ring = self.server.caster.ring
                # The app sends flicks to a side only while the ring is open.
                body["ring"] = "open" if ring.mode == "ring" or ring.shows_a_window else "chosen"
                # For the app's connection page: whether the phone could be shown, if this was about that.
                if status == 502 or ok and ring.mode == "item" and ring.front.kind == "phone":
                    body["phone"] = ok
        data = json.dumps(body).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            log.warning("The phone hung up before the reply was sent")

    def log_message(self, *_args):
        pass  # the handlers above log what matters


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second listener share the port silently.
    allow_reuse_address = False

    def __init__(self, address, caster, token, allowed_ips):
        self.caster = caster
        self.token = token
        self.allowed_ips = set(allowed_ips)
        super().__init__(address, Handler)

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer.server_bind also looks up this machine's name, which can hang
        # at login while the network is still coming up.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "flickcast", self.server_address[1]

    def handle_error(self, request, client_address):
        log.warning("Connection from %s broke off: %s", client_address[0], sys.exc_info()[1])


# --- commands ---------------------------------------------------------------


def lan_ip(towards="192.0.2.1"):
    """This laptop's address on the network that leads there. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((towards, 9))
            return probe.getsockname()[0]
        except OSError:
            return ""


def cmd_init(args):
    path = Path(args.config)
    if path.exists():
        raise ConfigError(f"{path} already exists, so it was left alone.")
    shutil.copyfile(EXAMPLE_CONFIG, path)
    set_config_value(path, "token", secrets.token_urlsafe(24))
    ip = lan_ip()
    if ip:
        set_config_value(path, "laptop_ip", ip)
    print(f"Created {path} with a new random token. laptop_ip is {ip or 'not set: no network'}.")


def cmd_pair(args):
    parser = load(args.config)
    adb = Adb([find_program("adb", parser.get("laptop", "adb_path", fallback="").strip())], "0.0.0.0")
    adb.start_server()
    devices = adb.usb_devices()
    if any(state == "unauthorized" for _, state in devices):
        raise AdbError("Unlock the phone, tick \"Always allow from this computer\" on the USB debugging "
                       "prompt, tap Allow, and run this again.")
    ready = [serial for serial, state in devices if state == "device"]
    if not ready:
        raise AdbError("No phone found on USB. Check the cable and that USB debugging is on.")
    if len(ready) > 1:
        raise AdbError(f"More than one phone on USB ({', '.join(ready)}). Unplug the others.")
    _, output = adb.run("-s", ready[0], "shell", "ip -f inet addr show wlan0", timeout=10)
    match = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", output)
    if not match:
        raise AdbError("The phone is not on Wi-Fi. Connect it to the same network and run this again.")
    set_config_value(args.config, "phone_ip", match.group(1))
    set_config_value(args.config, "phone_serial", ready[0])
    laptop_ip = lan_ip(match.group(1))
    if laptop_ip:
        set_config_value(args.config, "laptop_ip", laptop_ip)
    print(f"Phone IP is {match.group(1)}, saved to {args.config}.")
    adb = build_adb(load(args.config))
    adb.enable_wireless(ready[0])
    time.sleep(1)  # adb on the phone restarts to open the port
    try:
        adb.ensure_connected()
    except AdbError:
        if not adb.waiting_for_approval:
            raise
        # adb on the phone has just restarted, and forgets an approval given once.
        print('The phone asks again. Tick "Always allow from this computer" first, then tap Allow.', flush=True)
        if not adb.wait_for_approval():
            raise
    print("Wireless adb works.")
    # The USB link may still be coming back after the restart.
    send_to_app(adb, adb.serial, load(args.config))
    print("You can unplug the cable. Now run this, also if you did before: until then the listener "
          "and the firewall keep using the old settings.\n"
          "powershell -ExecutionPolicy Bypass -File laptop\\install.ps1")


def app_uri(what):
    return "--uri", f"content://{APP}.setup/{what}"


def require_app(adb, link):
    code, installed = adb.run("-s", link, "shell", "pm", "path", APP, timeout=10)
    if code is None or (code and installed):  # a missing app gives no output at all
        raise AdbError(adb.explain(installed))
    if not installed.startswith("package:"):
        raise AdbError(f"The flickCast app is not on the phone. Install it from {APP_DOWNLOAD} and run this again.")


def send_to_app(adb, link, parser):
    """Give the app the token and the addresses. They go through a pipe into the app, so the
    token never appears in a command line or in a folder that other apps can read."""
    require_app(adb, link)
    token = require_token(parser)
    pairing = {
        "token": token, "laptop_ip": require_ip(parser, "laptop_ip"), "phone_ip": require_ip(parser, "phone_ip"),
        "port": int(number(parser, "shared", "port", 8765)),
    }
    _, wrote = adb.run("-s", link, "shell", "content", "write", *app_uri("pairing"), send=json.dumps(pairing), timeout=20)
    _, answer = adb.run("-s", link, "shell", "content", "read", *app_uri("status"), timeout=20)
    # "content" reports success even when it fails, so only the app's own answer counts.
    try:
        status = json.loads(answer)
    except ValueError:
        raise AdbError(f"The app did not take the settings: {(wrote or answer or 'no answer')[:300]}") from None
    if status.get("problem") or status.get("proof") != proof(token, "pairing"):
        raise AdbError(f"The app did not take the settings: {status.get('problem') or 'it still has other ones'}")
    adb.run("-s", link, "shell", "am", "start", "-n", f"{APP}/.MainActivity", timeout=10)
    print("The app has its settings and is open on the phone. Allow what it asks for.")


def cmd_phone_log(args):
    """What the app saw and did, or the motion it recorded."""
    adb = build_adb(load(args.config))
    adb.ensure_connected()
    require_app(adb, adb.serial)
    what = "recordings" if args.recordings else "movement" if args.movement else "log"
    code, output = adb.run("-s", adb.serial, "shell", "content", "read", *app_uri(what), timeout=60)
    if code != 0 or "Error while accessing provider" in output:
        raise AdbError(f"The app did not answer: {output[:300]}")
    print(output)


def cmd_displays(args):
    parser = load(args.config) if Path(args.config).exists() else None
    found = displays.list_displays()
    for display in found:
        print(display.describe())
    wanted = parser.get("laptop", "screen", fallback="laptop") if parser else "laptop"
    print(f"\nThe mirror opens on: {displays.pick_screen(found, wanted).describe()}")


def cmd_check(args):
    parser = load(args.config)
    require_token(parser)
    failed = False
    try:
        screen = displays.pick_screen(
            displays.list_displays(), parser.get("laptop", "screen", fallback="laptop")
        )
        print(f"Screen OK    {screen.describe()}")
    except displays.DisplayError as err:
        failed = True
        print(f"Screen FAIL  {err}")
    try:
        print(f"scrcpy OK    {find_program('scrcpy', parser.get('laptop', 'scrcpy_path', fallback=''))}")
        adb = build_adb(parser)
        adb.start_server()
        print(f"Phone  OK    {adb.serial}, screen is {adb.ensure_connected()}")
    except (AdbError, ConfigError) as err:
        failed = True
        print(f"Phone  FAIL  {err}")
    return 1 if failed else 0


def setup_logging():
    LOG_DIR.mkdir(exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(
        LOG_DIR / "listener.log", maxBytes=500_000, backupCount=2, encoding="utf-8"
    )]
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, handlers=handlers, format="%(asctime)s %(levelname)-7s %(message)s"
    )


def make_server(parser, local_test=False, look=look_file()):
    adb = build_adb(parser)
    laptop = parser["laptop"]
    flick_opens = laptop.get("flick_opens", "").strip().lower() or "ring"
    if flick_opens not in ("ring", "phone"):
        raise ConfigError(f"flick_opens in config.ini must be ring or phone, not '{flick_opens}'")
    player = Player(
        [find_program("scrcpy", laptop.get("scrcpy_path", "").strip())],
        shlex.split(laptop.get("scrcpy_args", "")),
        adb_path=adb.command[0],
        log_path=LOG_DIR / "scrcpy.log",
    )
    ring = None
    if flick_opens == "ring":
        page = Page()
        ring = Ring(page, look_around=Around(adb.battery), is_light=lambda: is_light(read_look(look)),
                    skips=Skips(page, known=look.with_name("skipped.txt")))
    caster = Caster(
        adb, player,
        screen=laptop.get("screen", "laptop"),
        require_screen_on=laptop.getboolean("require_screen_on", True),
        cooldown=number(parser, "laptop", "cooldown_seconds", 2),
        start_timeout=number(parser, "laptop", "start_timeout_seconds", 12),
        windows=WindowList(number(parser, "laptop", "pick_after_seconds", 1.5)),
        ring=ring,
    )
    host, allowed = ("127.0.0.1", {"127.0.0.1"}) if local_test else ("0.0.0.0", {adb.phone_ip})
    port = int(number(parser, "shared", "port", 8765))
    try:
        return Server((host, port), caster, require_token(parser), allowed)
    except OSError as err:
        raise ConfigError(f"Port {port} is taken. Is the listener already running? ({err})") from err


def cmd_serve(args):
    setup_logging()
    try:
        parser = load(args.config)
        interval = number(parser, "laptop", "keepalive_seconds", 60)
        server = make_server(parser, args.local_test, look_file(args.config))
    except (ConfigError, ValueError) as err:
        log.error("%s", err)
        return 1

    if server.caster.player.is_running():
        log.info("The mirror is still open from before")
        server.caster.watch_screen()

    def warm_up():
        try:
            server.caster.adb.start_server()
        except (AdbError, OSError) as err:
            log.warning("%s", err)
        server.caster.prepare_ring()
        if interval > 0:
            server.caster.keep_connected(interval)

    threading.Thread(target=warm_up, daemon=True).start()
    log.info("Listening on port %d for %s", server.server_port, ", ".join(sorted(server.allowed_ips)))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopped")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to config.ini")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, func in (("init", cmd_init), ("pair", cmd_pair), ("displays", cmd_displays),
                       ("check", cmd_check), ("phone-log", cmd_phone_log), ("serve", cmd_serve)):
        sub = commands.add_parser(name)
        sub.set_defaults(func=func)
        if name == "phone-log":
            sub.add_argument("--recordings", action="store_true", help="show the recorded motion instead")
            sub.add_argument("--movement", action="store_true",
                             help="show the last two minutes of motion instead, to find out why a flick was missed")
        if name == "serve":
            sub.add_argument("--local-test", action="store_true",
                             help="only accept requests from this laptop, for testing with curl")
    args = parser.parse_args()
    displays.use_physical_pixels()
    try:
        return args.func(args) or 0
    except (ConfigError, AdbError, displays.DisplayError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
