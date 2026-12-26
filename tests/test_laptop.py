"""Runs the real listener over HTTP against a stand-in phone and scrcpy."""

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "laptop"))

import desktop  # noqa: E402
import displays  # noqa: E402
import listener  # noqa: E402
import player  # noqa: E402
import settings  # noqa: E402
from adb import Adb  # noqa: E402
from player import Player  # noqa: E402

PY = sys.executable
TOKEN = "test-token-0123456789"
SCREEN = displays.Display(0, "Laptop screen", "built-in", True, True, False, 0, 0, 1366, 768)
TV = displays.Display(1, "LG TV", "HDMI", False, False, False, 1366, 0, 1920, 1080)
TITLE = f"flickCast test {os.getpid()}"  # so parallel runs ignore each other
UP = {"usb": "", "tls": False, "connected": True, "listening": True, "authorized": True,
      "wake": "Awake", "app": True, "status": ""}


class FakeAdb(Adb):
    """The real class, with the one direct network call answered from the phone file."""

    def port_open(self, timeout=1.5):
        return json.loads(Path(os.environ["FAKE_PHONE"]).read_text())["listening"]


class FakeWindows:
    """Stands in for the Alt+Tab list, so that no test presses keys on this computer."""

    def __init__(self):
        self.moves = []

    def move(self, forward):
        self.moves.append(forward)

    def pick(self):
        self.moves.append("pick")


class ListenerCase(unittest.TestCase):
    """Shared setup; the cases are split so they can run side by side."""

    def build(self, phone=None, fake="", cooldown=0.0, allowed=("127.0.0.1",), monitors=(SCREEN, TV),
              start_timeout=10.0, serial="FAKEUSB123", screen="tv", ring=None):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.phone_file = self.dir / "phone.json"
        self.args_file = self.dir / "args.json"
        self.set_phone(**(phone or {}))
        os.environ["FAKE_PHONE"] = str(self.phone_file)
        os.environ["FAKE_SCRCPY_ARGS"] = str(self.args_file)
        adb = FakeAdb([PY, str(HERE / "fakes" / "fake_adb.py")], "192.0.2.50", phone_serial=serial)
        self.player = Player(
            [PY, str(HERE / "fakes" / "fake_scrcpy.py")], [f"--fake={fake}"],
            adb_path="C:/fake/adb.exe", log_path=self.dir / "scrcpy.log", title=TITLE,
        )
        self.windows = FakeWindows()
        self.caster = listener.Caster(adb, self.player, screen, cooldown=cooldown, start_timeout=start_timeout,
                                      find_displays=lambda: self.monitors, windows=self.windows, ring=ring)
        self.monitors = list(monitors)
        self.caster.screen_check_seconds = 0.2
        self.caster.dark_check_seconds = 10.0  # the fake adb starts slowly on a busy computer
        self.server = listener.Server(("127.0.0.1", 0), self.caster, TOKEN, allowed)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(lambda: self.player.is_running() and self.player.stop())

    def set_phone(self, **changes):
        self.phone_file.write_text(json.dumps({**UP, "serial": "192.0.2.50:5555", **changes}))

    def call(self, path="/toggle", method="POST", token=TOKEN):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=40)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        conn.request(method, path, headers=headers)
        reply = conn.getresponse()
        body = json.loads(reply.read())
        conn.close()
        return reply.status, body


class ToggleCase(ListenerCase):
    def test_toggle_starts_then_stops(self):
        self.build()
        status, body = self.call()
        self.assertEqual((status, body["state"]), (200, "playing"), body)
        self.assertEqual(self.call("/status", "GET")[1]["state"], "playing")
        status, body = self.call()
        self.assertEqual((status, body["state"]), (200, "stopped"), body)
        self.assertFalse(self.player.is_running())

    def test_window_is_placed_at_the_tv_corner(self):
        self.build()
        self.assertEqual(self.call("/start")[0], 200)
        seen = json.loads(self.args_file.read_text())
        options = dict(a[2:].split("=", 1) for a in seen["args"] if "=" in a)
        self.assertIn("--fullscreen", seen["args"])
        self.assertEqual(options["serial"], "192.0.2.50:5555")
        self.assertEqual((options["window-x"], options["window-y"]), ("1366", "0"))
        self.assertEqual(seen["adb"], "C:/fake/adb.exe")

    def test_start_and_stop_are_idempotent(self):
        self.build()
        self.assertEqual(self.call("/stop")[1]["message"], "Already stopped.")
        self.call("/start")
        self.assertEqual(self.call("/start")[1]["message"], "Already showing.")

    def test_cooldown_blocks_a_quick_second_flick(self):
        self.build(cooldown=1.5)
        self.assertEqual(self.call()[0], 200)
        status, body = self.call()
        self.assertEqual((status, body["state"]), (429, "playing"))
        time.sleep(1.6)
        self.assertEqual(self.call()[1]["state"], "stopped")

    def test_flick_during_start_is_refused(self):
        self.build()
        replies = []
        threads = [threading.Thread(target=lambda: replies.append(self.call()[0])) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(replies), [200, 409, 409, 409])
        self.assertTrue(self.player.is_running())

    def test_flick_during_the_background_check_still_works(self):
        self.build({"connected": False})
        real_connect = self.caster.adb.connect
        checking = threading.Event()

        def slow_connect(*args, **kwargs):
            checking.set()
            time.sleep(0.8)
            return real_connect(*args, **kwargs)

        self.caster.adb.connect = slow_connect
        threading.Thread(target=self.caster.keep_connected, args=(60,), daemon=True).start()
        self.assertTrue(checking.wait(5))
        status, body = self.call()
        self.assertEqual((status, body["state"]), (200, "playing"), body)

    def test_new_listener_adopts_a_leftover_window(self):
        self.build()
        self.call("/start")
        replacement = Player(self.player.command, log_path=self.dir / "other.log", title=TITLE)
        self.assertTrue(replacement.is_running())
        replacement.stop()
        self.assertFalse(self.player.is_running())

    def test_stubborn_window_is_ended(self):
        self.build(fake="stubborn")
        self.call("/start")
        self.assertEqual(self.call("/stop")[1]["state"], "stopped")

    def test_mirror_closes_when_the_tv_goes_away(self):
        self.build()
        self.assertEqual(self.call()[0], 200)
        time.sleep(1)
        self.assertTrue(self.player.is_running())
        self.monitors = [SCREEN]
        time.sleep(1.5)
        self.assertFalse(self.player.is_running())
        self.monitors = [SCREEN, TV]
        self.assertEqual(self.call()[1]["state"], "playing")

    def test_mirror_survives_closing_the_lid(self):
        self.build()
        self.assertEqual(self.call()[0], 200)
        self.monitors = [displays.Display(0, "LG TV", "HDMI", False, True, False, 0, 0, 1366, 768)]
        time.sleep(1.5)
        self.assertTrue(self.player.is_running())

    def test_mirror_moved_to_the_laptop_screen_is_closed(self):
        self.build()
        self.assertEqual(self.call()[0], 200)
        self.monitors = [displays.Display(0, "Laptop screen", "built-in", True, True, False, 1366, 0, 1366, 768),
                         displays.Display(1, "LG TV", "HDMI", False, False, False, 2732, 0, 1920, 1080)]
        time.sleep(1.5)
        self.assertFalse(self.player.is_running())

    def test_mirror_on_the_laptop(self):
        with mock.patch.object(player, "bring_to_front") as front:
            self.build(screen="laptop")
            self.assertEqual(self.call()[1]["message"], "Now showing on the laptop.")
        front.assert_called_once_with(self.player._window()[0])
        args = json.loads(self.args_file.read_text())["args"]
        self.assertIn("--window-x=0", args)
        self.assertNotIn("--always-on-top", args)
        # Only the user can move it, for example with Win+Shift+arrow. That is no reason to stop.
        self.monitors = [displays.Display(0, "Laptop screen", "built-in", True, True, False, 5000, 0, 1366, 768),
                         displays.Display(1, "LG TV", "HDMI", False, False, False, 0, 0, 1920, 1080)]
        time.sleep(1.5)
        self.assertTrue(self.player.is_running())

    def test_mirror_closes_with_the_lid(self):
        with mock.patch.object(player, "bring_to_front"):
            self.build(screen="laptop")
            self.assertEqual(self.call()[0], 200)
        self.monitors = [TV]
        time.sleep(1.5)
        self.assertFalse(self.player.is_running())

    def test_nothing_covers_the_mirror_on_a_tv(self):
        with mock.patch.object(player, "bring_to_front") as front:
            self.build()
            self.assertEqual(self.call()[1]["message"], "Now showing on LG TV.")
        front.assert_not_called()
        self.assertIn("--always-on-top", json.loads(self.args_file.read_text())["args"])

    def test_windows_can_be_switched_only_while_showing(self):
        self.build(cooldown=60.0)
        status, body = self.call("/next")
        self.assertEqual((status, body["state"], self.windows.moves), (409, "stopped", []))
        self.assertEqual(self.call()[0], 200)
        # The pause between starting and stopping doesn't apply here.
        self.assertEqual([self.call(p)[1]["message"] for p in ("/next", "/next", "/previous")],
                         ["Next window.", "Next window.", "Previous window."])
        self.assertEqual(self.windows.moves, [True, True, False])
        self.assertEqual(self.call("/next", token="wrong-token-0123456")[0], 401)
        self.assertEqual(self.call("/next", "GET")[0], 404)
        self.assertEqual(len(self.windows.moves), 3)

    def test_stopping_closes_the_window_list_first(self):
        self.build()
        self.call()
        self.windows.pick = lambda: self.windows.moves.append(self.player.is_running())
        self.assertEqual(self.call()[1]["state"], "stopped")
        self.assertEqual(self.windows.moves, [True])

    def test_a_window_list_that_stays_shut_explains(self):
        self.build()
        self.call()

        def refuse(forward):
            raise desktop.ListError("Windows did not open the window list.")

        self.windows.move = refuse
        status, body = self.call("/previous")
        self.assertEqual((status, body["message"], body["state"]),
                         (502, "Windows did not open the window list.", "playing"))

    def test_mirror_survives_an_unreadable_layout(self):
        self.build()
        self.assertEqual(self.call()[0], 200)

        def locked():
            raise displays.DisplayError("The laptop is locked.")

        self.caster.find_displays = locked
        time.sleep(1.5)
        self.assertTrue(self.player.is_running())

    def test_leftover_mirror_is_watched_after_a_restart(self):
        self.build()
        self.assertEqual(self.call()[0], 200)
        restarted = listener.Caster(self.caster.adb, Player(self.player.command, title=TITLE), "tv",
                                    find_displays=lambda: [SCREEN])
        restarted.screen_check_seconds = 0.2
        restarted.watch_screen()
        time.sleep(1.5)
        self.assertFalse(self.player.is_running())

    def test_mirror_that_drops_can_be_started_again(self):
        self.build(fake="drop")
        self.assertEqual(self.call("/start")[0], 200)
        time.sleep(1.5)
        self.assertEqual(self.call("/status", "GET")[1]["state"], "stopped")
        self.assertEqual(self.call()[1]["state"], "playing")


class FailureCase(ListenerCase):
    def test_scrcpy_error_text_reaches_the_phone(self):
        self.build(fake="refuse")
        status, body = self.call()
        self.assertEqual((status, body["state"]), (502, "stopped"))
        self.assertIn("Could not find any ADB device", body["message"])

    def test_scrcpy_without_a_window_times_out(self):
        self.build(fake="nowindow", start_timeout=1)
        status, body = self.call()
        self.assertEqual((status, body["state"]), (502, "stopped"))
        self.assertIn("no window", body["message"])

    def test_dropped_adb_reconnects(self):
        self.build({"connected": False})
        self.assertEqual(self.call()[1]["state"], "playing")

    def test_restarted_phone_recovers_over_usb(self):
        self.build({"connected": False, "listening": False, "usb": "device"})
        self.assertEqual(self.call()[1]["state"], "playing")

    def test_restarted_phone_recovers_over_wireless_debugging(self):
        self.build({"connected": False, "listening": False, "tls": True})
        self.assertEqual(self.call()[1]["state"], "playing")

    def test_another_phone_on_usb_is_left_alone(self):
        self.build({"connected": False, "listening": False, "usb": "device"}, serial="MYPHONE")
        self.assertEqual(self.call()[0], 502)
        self.assertFalse(json.loads(self.phone_file.read_text())["listening"])

    def test_silent_adb_explains(self):
        self.build({"connected": False, "listening": False})
        self.assertIn("No answer from 192.0.2.50:5555", self.call()[1]["message"])
        with self.assertRaises(listener.ToggleError) as ctx:
            self.caster.handle("start", from_phone=True)
        self.assertIn("Plug it into the laptop by USB", str(ctx.exception))

    def test_check_reconnects_without_showing_anything(self):
        self.build({"connected": False}, cooldown=60.0)
        status, body = self.call("/check", "GET")
        self.assertEqual((status, body["ok"], body["state"]), (200, True, "stopped"), body)
        self.assertTrue(json.loads(self.phone_file.read_text())["connected"])
        # It is no flick, so one right after it has to work.
        self.assertEqual(self.call()[1]["state"], "playing")
        # Reconnecting now would cut off the mirror.
        self.set_phone(connected=False)
        status, body = self.call("/check", "GET")
        self.assertEqual((status, body["state"]), (200, "playing"), body)
        self.assertFalse(json.loads(self.phone_file.read_text())["connected"])
        self.assertEqual(self.call("/check", "GET", token="wrong-token-0123456")[0], 401)
        self.assertEqual(self.call("/check")[0], 404)

    def test_check_explains(self):
        self.build({"connected": False, "listening": False})
        status, body = self.call("/check", "GET")
        self.assertEqual((status, body["ok"], body["state"]), (502, False, "stopped"))
        self.assertIn("No answer from 192.0.2.50:5555", body["message"])
        self.build(monitors=(SCREEN,))
        self.assertIn("TV is not connected", self.call("/check", "GET")[1]["message"])

    def test_unauthorized_phone_explains(self):
        self.build({"connected": False, "authorized": False})
        self.assertIn("tap Allow", self.call()[1]["message"])

    def test_unapproved_phone_on_usb_explains(self):
        self.build({"connected": False, "listening": False, "usb": "unauthorized"})
        self.assertIn("tap Allow", self.call()[1]["message"])

    def test_background_check_reconnects_after_approval(self):
        self.build({"connected": False, "authorized": False})
        adb = self.caster.adb
        self.assertFalse(adb.refresh())
        self.set_phone()  # the user taps Allow
        self.assertTrue(adb.refresh())
        self.set_phone(connected=False)
        self.assertTrue(adb.refresh())

    def test_background_check_asks_for_approval_only_once(self):
        self.build({"connected": False, "authorized": False})
        adb = self.caster.adb
        tries = []
        real_connect = adb.connect
        adb.connect = lambda: tries.append(1) or real_connect()
        self.assertEqual([adb.refresh() for _ in range(3)], [False] * 3)
        self.assertEqual(len(tries), 1)
        self.set_phone(connected=False)
        self.assertEqual(self.call()[1]["state"], "playing")

    def test_missing_tv_explains(self):
        self.build(monitors=(SCREEN,))
        self.assertIn("TV is not connected", self.call()[1]["message"])


class PairCase(ListenerCase):
    def pair(self, wait=60, **phone):
        phone.setdefault("status", json.dumps({"paired": True, "proof": listener.proof(TOKEN, "pairing")}))
        self.build({"usb": "device", "connected": False, "listening": False, **phone})
        config = self.dir / "config.ini"
        config.write_text(settings.EXAMPLE_CONFIG.read_text("utf8").replace("CHANGE_ME", TOKEN), "utf8")

        class PairAdb(FakeAdb):
            def __init__(self, command, *args):
                super().__init__([PY, str(HERE / "fakes" / "fake_adb.py")], *args)

            def wait_for_approval(self, seconds=wait):
                return super().wait_for_approval(seconds)

        for name, value in (("Adb", PairAdb), ("find_program", lambda *args: "adb")):
            self.addCleanup(setattr, listener, name, getattr(listener, name))
            setattr(listener, name, value)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                listener.cmd_pair(type("Args", (), {"config": config}))
            finally:
                self.saved = listener.load(config)
        return out.getvalue()

    def test_pair_saves_the_phone(self):
        out = self.pair()
        self.assertIn("Wireless adb works.", out)
        self.assertNotIn("asks again", out)
        self.assertEqual(self.saved["shared"]["phone_ip"], "192.0.2.50")
        self.assertEqual(self.saved["laptop"]["phone_serial"], "FAKEUSB123")
        phone = json.loads(self.phone_file.read_text())
        self.assertEqual(json.loads(phone["written"]), {
            "token": TOKEN, "laptop_ip": self.saved["shared"]["laptop_ip"], "phone_ip": "192.0.2.50", "port": 8765,
        })
        self.assertTrue(phone["opened"].endswith("/.MainActivity"))
        self.assertNotIn(TOKEN, out)

    def test_pair_does_not_need_the_usb_link_after_the_restart(self):
        for error in ("adb.exe: device 'FAKEUSB123' not found", "error: device unauthorized."):
            with self.subTest(error=error):
                out = self.pair(usb_after_restart=error)
                self.assertIn("The app has its settings", out)
                self.assertIn("install.ps1", out)

    def test_a_lost_connection_is_not_a_missing_app(self):
        self.build({"connected": False})
        with self.assertRaises(listener.AdbError) as ctx:
            listener.require_app(self.caster.adb, self.caster.adb.serial)
        self.assertNotIn("Install it", str(ctx.exception))

    def test_pair_explains_when_the_app_is_missing(self):
        with self.assertRaises(listener.AdbError) as ctx:
            self.pair(app=False)
        self.assertIn("Install it from https://", str(ctx.exception))

    def test_pair_notices_when_the_app_did_not_take_the_settings(self):
        for status, reason in (("", "Error while accessing"), (json.dumps({"problem": "too short"}), "too short"),
                               (json.dumps({"paired": True, "proof": "old"}), "still has other ones")):
            with self.subTest(status=status), self.assertRaises(listener.AdbError) as ctx:
                self.pair(status=status)
            self.assertIn(reason, str(ctx.exception))

    def test_pair_waits_when_the_phone_asks_again(self):
        out = self.pair(authorized=False, allowed_after=2)
        self.assertIn("The phone asks again.", out)
        self.assertIn("Wireless adb works.", out)

    def test_pair_gives_up_when_nobody_answers(self):
        with self.assertRaises(listener.AdbError) as ctx:
            self.pair(wait=2, authorized=False)
        self.assertIn("Always allow", str(ctx.exception))


class GateCase(ListenerCase):
    def test_screen_off_does_not_start_or_stop(self):
        self.build({"wake": "Asleep"})
        self.assertEqual(self.call()[0], 409)
        self.assertFalse(self.player.is_running())
        self.set_phone()
        self.call()
        self.set_phone(wake="Asleep")
        self.assertEqual(self.call()[0], 409)
        self.assertTrue(self.player.is_running())

    def test_stop_works_when_the_phone_is_gone(self):
        self.build()
        self.call()
        self.set_phone(connected=False, listening=False)
        self.assertEqual(self.call()[1]["state"], "stopped")

    def test_token_is_required(self):
        self.build()
        for bad in (None, "", "wrong", TOKEN + "x", TOKEN[:-1], "\u00e9"):
            self.assertEqual(self.call(token=bad)[0], 401, bad)
        self.assertFalse(self.player.is_running())

    def test_other_addresses_are_refused(self):
        self.build(allowed=("192.0.2.50",))
        status, body = self.call(token="wrong")
        self.assertEqual((status, body), (403, {"ok": False, "message": "Forbidden."}))
        status, body = self.call()
        self.assertEqual(status, 403)
        self.assertIn("This phone is now 127.0.0.1", body["message"])
        self.assertFalse(self.player.is_running())

    def test_proves_itself_without_the_token(self):
        self.build()
        nonce = "0123456789abcdef"
        status, body = self.call(f"/hello?nonce={nonce}", "GET", token=None)
        self.assertEqual((status, body["proof"]), (200, listener.proof(TOKEN, nonce)))
        self.assertNotIn(TOKEN, json.dumps(body))
        self.assertEqual(self.call("/hello?nonce=pairing", "GET", token=None)[0], 400)

    def test_proves_itself_only_to_the_phone(self):
        self.build(allowed=("192.0.2.50",))
        status, body = self.call("/hello?nonce=0123456789abcdef", "GET", token=None)
        self.assertEqual(status, 403)
        self.assertNotIn("proof", body)

    def test_proof_matches_the_one_in_the_app(self):
        # LaptopTest.kt checks the same value.
        self.assertEqual(listener.proof(TOKEN, "00ff"),
                         "4a34f1a7cd315340ac59f69b2d04be45a52c04685e789b6d8f6425cfffd23437")

    def test_get_cannot_toggle(self):
        self.build()
        self.assertEqual(self.call("/toggle", "GET")[0], 404)
        self.assertFalse(self.player.is_running())

    def test_port_cannot_be_shared(self):
        self.build()
        with self.assertRaises(OSError):
            listener.Server(("127.0.0.1", self.port), self.caster, TOKEN, ())


class PickScreenCase(unittest.TestCase):
    def test_choices(self):
        dp = displays.Display(2, "Desk", "DisplayPort", False, False, False, -1920, 0, 1920, 1080)
        self.assertEqual(displays.pick_screen([TV, SCREEN, dp]), SCREEN)
        self.assertEqual(displays.pick_screen([SCREEN, TV, dp], "laptop"), SCREEN)
        self.assertEqual(displays.pick_screen([SCREEN, TV, dp], "tv"), TV)
        self.assertEqual(displays.pick_screen([SCREEN, TV, dp], "0"), SCREEN)
        self.assertEqual(displays.pick_screen([SCREEN, TV, dp], "2"), dp)
        self.assertEqual(displays.pick_screen([SCREEN, TV, dp], "lg"), TV)

    def test_bad_choices_explain(self):
        copy = displays.Display(1, "LG TV", "HDMI", False, True, True, 0, 0, 1366, 768)
        second = displays.Display(2, "Other", "HDMI", False, False, False, 9, 0, 1, 1)
        for shown, wanted, text in (
            ([TV], "laptop", "Open the lid"),
            ([SCREEN], "tv", "not connected"),
            ([SCREEN], "1", "only sees 1"),
            ([SCREEN, TV], "sony", "No display is called"),
            ([SCREEN, copy], "tv", "choose Extend"),
            ([SCREEN, TV, second], "tv", "More than one"),
        ):
            with self.subTest(wanted=wanted, text=text), self.assertRaises(displays.DisplayError) as ctx:
                displays.pick_screen(shown, wanted)
            self.assertIn(text, str(ctx.exception))


class WindowListCase(unittest.TestCase):
    """The rules around the keys. The keys themselves only show their effect on a real desktop."""

    def setUp(self):
        self.pressed = []
        self.open = False
        self.opens = True

        def press(*keys):
            self.pressed.append(keys)
            self.open = self.opens and desktop.ENTER not in keys

        patch = mock.patch.object(desktop, "_press", press)
        patch.start()
        self.addCleanup(patch.stop)
        self.windows = desktop.WindowList(pick_after=0.4)
        self.windows.is_open = lambda: self.open
        self.windows._in_front = lambda: self.open

    def test_opens_moves_and_picks_after_a_pause(self):
        for forward in (True, True, False):
            self.windows.move(forward)
            time.sleep(0.2)  # each move starts the pause again
        self.assertEqual(self.pressed, [(desktop.CTRL, desktop.ALT, desktop.TAB), (desktop.TAB,),
                                        (desktop.SHIFT, desktop.TAB)])
        time.sleep(0.6)
        self.assertEqual(self.pressed[3:], [(desktop.ENTER,)])

    def test_never_presses_enter_without_the_list(self):
        self.windows.move(False)
        self.assertEqual(self.pressed, [(desktop.CTRL, desktop.ALT, desktop.SHIFT, desktop.TAB)])
        self.open = False  # closed with the mouse, say
        time.sleep(0.8)
        self.windows.pick()
        self.assertEqual(len(self.pressed), 1)

    def test_explains_a_list_that_does_not_open(self):
        self.opens = False
        with self.assertRaisesRegex(desktop.ListError, "locked"):
            self.windows.move(True)
        time.sleep(0.6)
        self.assertEqual(len(self.pressed), 1)


class ConfigCase(unittest.TestCase):
    def write(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "config.ini"
        path.write_text(text, "utf-8-sig")
        return path

    def test_example_is_refused_until_edited(self):
        parser = settings.read_config(settings.EXAMPLE_CONFIG, "")
        with self.assertRaises(settings.ConfigError):
            settings.require_token(parser)

    def test_edit_keeps_comments(self):
        path = self.write("[shared]\n# note about token\ntoken = CHANGE_ME\nphone_ip =\nport = 1\n[laptop]\n")
        settings.set_config_value(path, "token", r"a\1b%c")
        settings.set_config_value(path, "phone_ip", "10.0.0.2")
        self.assertEqual(
            path.read_text("utf-8"),
            "[shared]\n# note about token\ntoken = a\\1b%c\nphone_ip = 10.0.0.2\nport = 1\n[laptop]\n",
        )
        self.assertEqual(settings.read_config(path, "").get("shared", "token"), r"a\1b%c")


if __name__ == "__main__":
    unittest.main()
