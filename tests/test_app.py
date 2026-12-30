"""Tests the laptop's app: its switch, what it says about the devices, and its page."""

import http.client
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.test_laptop import HERE, PY, SCREEN, TOKEN, TV, UP, FakeAdb, ListenerCase

import app
import devices
import listener
import look
import page
import switch
from switch import OFF, ON, TAKEN, Switch, SwitchError

TASK = "<Triggers><LogonTrigger><Enabled>{}</Enabled></LogonTrigger></Triggers><Settings><Enabled>true</Enabled></Settings>"
CONFIG = """[shared]
token = {token}
laptop_ip = 192.0.2.1
phone_ip = 192.0.2.50
port = {port}
[laptop]
screen = tv
phone_serial = {serial}
"""


class Tasks:
    """Stands in for Windows' task scheduler."""

    def __init__(self, run=lambda: None, end=lambda: None, there=True, at_login="false"):
        self.run, self.end, self.there, self.at_login, self.asked = run, end, there, at_login, []

    def __call__(self, what, *_):
        self.asked.append(what)
        if not self.there:
            return 1, ""
        if what == "/query":
            return 0, TASK.format(self.at_login)
        {"/run": self.run, "/end": self.end}[what]()
        return 0, ""


class LaptopAsksCase(ListenerCase):
    """What the listener lets the laptop itself do, which is not the phone here."""

    def ask(self, method, path, token=TOKEN, sender="127.0.0.1"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=40, source_address=(sender, 0))
        conn.request(method, path, headers={"Authorization": f"Bearer {token}"})
        reply = conn.getresponse()
        return reply.status, json.loads(reply.read())

    def test_it_may_look_but_not_flick(self):
        self.build(allowed=("192.0.2.50",))
        self.assertEqual(self.ask("GET", "/status")[0], 200)
        self.assertEqual(self.ask("GET", "/check"), (200, {"ok": True, "message": "The laptop can show this phone.", "state": "stopped"}))
        for path in ("/toggle", "/start", "/next"):
            self.assertEqual(self.ask("POST", path)[0], 403, path)
        for path in ("/status", "/check"):
            self.assertEqual(self.ask("GET", path, token="wrong")[0], 403, path)

    def test_turning_off_closes_the_mirror_and_ends_the_listener(self):
        self.build(allowed=("192.0.2.50",))
        self.caster.handle("start")
        self.assertTrue(self.player.is_running())
        self.assertEqual(self.ask("POST", "/off"), (200, {"ok": True, "message": "Turned off."}))
        self.assertFalse(self.player.is_running())
        with self.assertRaises(listener.ToggleError):  # no flick can come in between
            self.caster.handle("start")

    def test_only_the_laptop_can_turn_it_off(self):
        self.build(allowed=("127.0.0.2",))
        self.assertEqual(self.ask("POST", "/off", sender="127.0.0.2")[0], 403)
        self.assertEqual(self.ask("POST", "/off", token="wrong")[0], 403)
        self.assertEqual(self.ask("GET", "/off")[0], 404 if "127.0.0.1" in self.server.allowed_ips else 403)
        self.assertEqual(self.ask("GET", "/status", sender="127.0.0.2")[0], 200)


class SwitchCase(ListenerCase):
    def make(self, tasks=None, token=TOKEN):
        self.build(allowed=("192.0.2.50",))
        self.log = self.dir / "listener.log"
        self.log.write_text("2026-12-28 10:00:00,000 ERROR   An old problem\n")
        return Switch(self.port, token, self.log, tasks or Tasks())

    def stop_listening(self):
        self.server.shutdown()
        self.server.server_close()

    def test_on_and_off(self):
        turned = self.make()
        self.assertEqual(turned.look(), ON)
        ended = threading.Thread(target=lambda: (self.server.serve_forever(), self.server.server_close()))
        self.stop_listening()
        self.assertEqual(turned.look(), OFF)
        # The task starts it again, which takes a moment.
        self.server = listener.Server(("127.0.0.1", self.port), self.caster, TOKEN, ("192.0.2.50",))
        self.server.server_close()

        def run():
            time.sleep(0.5)
            self.server = listener.Server(("127.0.0.1", self.port), self.caster, TOKEN, ("192.0.2.50",))
            ended.start()

        turned.tasks = Tasks(run=lambda: threading.Thread(target=run).start())
        turned.turn_on()
        self.assertEqual(turned.look(), ON)
        turned.turn_off()
        self.assertEqual(turned.look(), OFF)
        self.assertEqual(turned.tasks.asked, ["/run"])  # it ended by itself
        turned.turn_off()  # nothing to do

    def test_a_failed_start_says_why(self):
        turned = self.make()
        self.stop_listening()

        def fail():
            with open(self.log, "a") as file:
                file.write("2026-12-29 10:00:00,000 INFO    Hello\n2026-12-29 10:00:00,000 ERROR   Port 8765 is taken.\n")

        turned.tasks = Tasks(run=fail)
        with self.assertRaisesRegex(SwitchError, "^Port 8765 is taken.$"):
            turned.turn_on()
        turned.tasks = Tasks()
        with self.assertRaisesRegex(SwitchError, "within 0.5 seconds"):
            turned.turn_on(patience=0.5)
        turned.tasks = Tasks(there=False)
        with self.assertRaisesRegex(SwitchError, "install.ps1"):
            turned.turn_on()

    def test_a_listener_with_an_older_token_is_ended_by_windows(self):
        turned = self.make(token="another-token-0123456789")
        self.assertEqual(turned.look(), ON)
        turned.tasks = Tasks(end=self.stop_listening)
        turned.turn_off()
        self.assertEqual((turned.look(), turned.tasks.asked), (OFF, ["/end"]))

    def test_another_program_on_the_port(self):
        turned = self.make()
        self.stop_listening()
        other = http.server.HTTPServer(("127.0.0.1", self.port), http.server.BaseHTTPRequestHandler)
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        with mock.patch("sys.stderr"):
            self.assertEqual(turned.look(), TAKEN)

    def test_whether_it_starts_at_login(self):
        for tasks, expected in ((Tasks(at_login="false"), False), (Tasks(at_login="true"), True), (Tasks(there=False), None)):
            self.assertIs(Switch(1, TOKEN, None, tasks).installed(), expected)


class DevicesCase(unittest.TestCase):
    def look(self, may_connect=False, **phone):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "phone.json"
        self.file.write_text(json.dumps({**UP, "serial": "192.0.2.50:5555", **phone}))
        os.environ["FAKE_PHONE"] = str(self.file)
        self.adb = FakeAdb([PY, str(HERE / "fakes" / "fake_adb.py")], "192.0.2.50", phone_serial="FAKEUSB123")
        return [(d.name, d.state, d.battery, d.text) for d in devices.phones(self.adb, may_connect=may_connect)]

    def test_connected(self):
        self.assertEqual(self.look(), [("Test phone", "on", 61, "Connected over Wi-Fi, screen on")])
        self.assertEqual(self.look(wake="Asleep", usb="device", other="device"),
                         [("Test phone", "on", 61, "Connected over Wi-Fi, screen off"),
                          ("Tab S9", "on", None, "Not paired with flickCast")])

    def test_what_has_to_be_done(self):
        for phone, state, text in (
            ({"app": False}, "problem", "flickCast is closed on it"),
            ({"connected": False, "usb": "device"}, "problem", "Only connected by cable"),
            ({"connected": False, "usb": "unauthorized"}, "problem", "tap Allow"),
            ({"connected": False, "listening": False}, "off", "Not connected"),
        ):
            with self.subTest(phone):
                found = self.look(**phone)
                self.assertEqual((len(found), found[0][1]), (1, state))
                self.assertIn(text, found[0][3])

    def test_connects_only_if_it_may(self):
        self.assertEqual(self.look(connected=False)[0][1], "off")
        self.assertFalse(json.loads(self.file.read_text())["connected"])
        self.assertEqual(self.look(may_connect=True, connected=False)[0][1], "on")

    def test_screens(self):
        def look(shown, wanted):
            return [(d.name, d.state, d.text) for d in devices.screens(shown, wanted)]

        self.assertEqual(look([SCREEN, TV], "tv"), [("Laptop screen", "on", "1366 x 768"),
                                                   ("LG TV", "on", "HDMI, 1920 x 1080, flickCast opens here")])
        self.assertEqual(look([SCREEN, TV], "laptop")[0][2], "1366 x 768, flickCast opens here")
        laptop, missing = look([SCREEN], "tv")
        self.assertEqual((laptop[2], missing[:2]), ("1366 x 768", ("TV", "problem")))
        self.assertIn("not connected", missing[2])


class FakeSwitch:
    port = 8765

    def __init__(self, power=OFF, at_login=False, fails=None, check=None):
        self.power, self.at_login, self.fails, self.check = power, at_login, fails, check

    def look(self):
        return self.power

    def installed(self):
        return self.at_login

    def turn_on(self):
        if self.fails:
            raise SwitchError(self.fails)
        self.power = ON

    def turn_off(self):
        self.power = OFF

    def ask(self, *_):
        return self.check


class MakesApps:
    def make(self, power=OFF, serial="FAKEUSB123", **more):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "config.ini"
        self.config.write_text(CONFIG.format(token=TOKEN, port=8765, serial=serial))
        phone = Path(folder.name) / "phone.json"
        phone.write_text(json.dumps({**UP, "serial": "192.0.2.50:5555"}))
        self.phone = lambda: json.loads(phone.read_text())
        os.environ["FAKE_PHONE"] = str(phone)
        self.switch = FakeSwitch(power, **more)
        self.monitors = [SCREEN, TV]
        return app.App(self.config, None, lambda *_: self.switch,
                       lambda _: FakeAdb([PY, str(HERE / "fakes" / "fake_adb.py")], "192.0.2.50", phone_serial="FAKEUSB123"),
                       lambda: self.monitors)


class AppCase(MakesApps, unittest.TestCase):
    def test_turning_on_and_off(self):
        shown = self.make()
        self.assertIs(shown.look_at_phones(), False)  # it waits for the switch
        shown.look_at_power()
        self.assertEqual((shown.shown["power"], shown.shown["line"]), (OFF, "Flicks do nothing until you turn it on."))
        shown.order("on").join()
        self.assertEqual((shown.shown["power"], shown.shown["busy"], shown.shown["says"]), (ON, "", ""))
        self.assertIn("open the ring", shown.shown["line"])
        shown.order("off").join()
        self.assertEqual(shown.shown["power"], OFF)
        self.assertIsNone(shown.order("something else"))

    def test_only_one_thing_at_a_time(self):
        shown = self.make()
        shown.look_at_power()
        go = threading.Event()
        self.switch.turn_on = lambda: go.wait(5)
        first = shown.order("on")
        self.assertEqual(shown.shown["busy"], "on")
        self.assertIsNone(shown.order("off"))
        go.set()
        first.join()
        self.assertEqual(shown.shown["busy"], "")

    def test_a_failure_is_shown(self):
        shown = self.make(fails="Port 8765 is taken.")
        shown.look_at_power()
        with self.assertLogs("flickcast.app"):
            shown.order("on").join()
        self.assertEqual([shown.shown[key] for key in ("power", "busy", "says", "fine")], [OFF, "", "Port 8765 is taken.", False])
        self.switch.power = TAKEN
        shown.look_at_power()
        self.assertEqual(shown.shown["power"], OFF)
        self.assertIn("Another program uses port 8765", shown.shown["line"])

    def test_says_when_it_also_starts_at_login(self):
        shown = self.make(at_login=True)
        shown.look_at_power()
        self.assertEqual(shown.shown["line"], "It starts by itself when you log in again.")

    def test_check(self):
        shown = self.make()
        shown.look_at_power()
        shown.order("check").join()
        self.assertEqual(shown.shown["says"], "The phone and the screen are ready. Turn flickCast on to use them.")
        self.assertEqual(shown.shown["phones"][0]["name"], "Test phone")
        self.monitors = [SCREEN]
        with self.assertLogs("flickcast.app"):
            shown.order("check").join()
        self.assertIn("The TV is not connected", shown.shown["says"])
        self.switch.power = ON
        for answer, fine, text in (((200, {}), True, "Everything works"), ((502, {"message": "No TV."}), False, "No TV."),
                                   ((403, {}), False, "off and on again"), ((0, {}), False, "didn't answer")):
            self.switch.check = answer
            with self.subTest(answer), mock.patch.object(app.log, "warning"):
                shown.order("check").join()
                self.assertEqual(shown.shown["fine"], fine)
                self.assertIn(text, shown.shown["says"])

    def test_what_is_missing(self):
        shown = self.make(serial="")
        shown.look_at_power()
        self.assertEqual((shown.shown["power"], shown.shown["line"]), ("unset", app.NOT_PAIRED))
        self.assertIsNone(shown.order("on"))
        self.config.write_text(CONFIG.format(token=TOKEN, port=8765, serial="FAKEUSB123"))  # paired meanwhile
        self.switch.at_login = None
        shown.look_at_power()
        self.assertEqual(shown.shown["line"], app.NOT_INSTALLED)
        shown._adb_stays = False
        with mock.patch.object(app.Adb, "server_runs", return_value=True):
            shown.end()  # closing the window now must work too
        self.assertTrue(self.phone()["killed"])
        shown._order.release()
        shown._link.release()
        self.switch.at_login = False
        shown.look_at_power()
        self.assertEqual(shown.shown["power"], OFF)
        self.config.unlink()
        shown.look_at_power()
        self.assertIn("listener.py init", shown.shown["line"])

    def test_the_look_is_remembered(self):
        def opened_again():
            return app.App(self.config, None).shown["look"]

        shown = self.make()
        self.assertEqual(shown.shown["look"], "windows")
        for look in ("light", "dark", "windows"):
            shown.choose_look(look)
            self.assertEqual((shown.shown["look"], opened_again()), (look, look))
        shown.choose_look("dark")
        shown.choose_look("pink")
        self.assertEqual((shown.shown["look"], opened_again()), ("dark", "dark"))
        for junk in (b"pink", b"\xff\xfe"):
            shown.look_file.write_bytes(junk)
            self.assertEqual(opened_again(), "windows")
        shown.look_file.unlink()
        shown.look_file.mkdir()  # nothing can be saved there
        with self.assertLogs("flickcast.app", "WARNING"):
            shown.choose_look("light")
        self.assertEqual(shown.shown["look"], "light")

    def test_only_light_and_dark_need_another_frame(self):
        with mock.patch.object(look.winreg, "QueryValueEx", return_value=(0, 4)):
            self.assertEqual([app.is_light(look) for look in app.LOOKS], [False, True, False])
        with mock.patch.object(look.winreg, "QueryValueEx", return_value=(1, 4)):
            self.assertEqual([app.is_light(look) for look in app.LOOKS], [True, True, False])
        with mock.patch.object(look.winreg, "QueryValueEx", side_effect=FileNotFoundError):
            self.assertTrue(app.is_light("windows"))

    def test_leaves_no_adb_behind(self):
        # (runs before the app, power at the start, power at the end) -> whether adb is ended
        for before, power, after, ended in ((False, OFF, OFF, True), (True, OFF, OFF, False), (True, ON, OFF, True),
                                            (False, OFF, ON, False)):
            with self.subTest(before=before, power=power, after=after):
                shown = self.make(power)
                with mock.patch.object(app.Adb, "server_runs", return_value=before):
                    shown.look_at_power()
                    shown.look_at_phones()
                self.switch.power = after
                with mock.patch.object(app.Adb, "server_runs", return_value=True):
                    shown.end()
                self.assertEqual(self.phone().get("killed", False), ended)


class AppPageCase(MakesApps, unittest.TestCase):
    """The page in the real browser, but without a window."""

    def setUp(self):
        self.app = self.make()
        self.app.look_at_power()
        self.app.look_at_screens()
        self.server = app._Server(self.app)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, host=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        conn.request(method, path, body, headers={"Host": host or self.server.host})
        reply = conn.getresponse()
        return reply.status, reply.read()

    def test_answers_only_its_own_page(self):
        start = f"/{self.server.secret}/"
        for name, (file, _) in app.FILES.items():
            self.assertEqual(self.ask("GET", start + name), (200, (page.FOLDER / file).read_bytes()))
        self.assertEqual(json.loads(self.ask("GET", start + "state?after=-1")[1])["power"], OFF)
        for method, path, host in (("GET", "/", None), ("GET", start + "../app.py", None), ("GET", start, "example.com"),
                                   ("POST", "/order", None), ("POST", start + "order", "example.com"),
                                   ("POST", start + "look", "example.com"), ("POST", start + "x", None)):
            self.assertEqual(self.ask(method, path, host, "on" if method == "POST" else None)[0], 404, (method, path, host))
        self.assertEqual(self.switch.power, OFF)
        version = self.app.version
        self.assertEqual(self.ask("POST", start + "order", body="on")[0], 204)
        self.assertNotEqual(json.loads(self.ask("GET", f"{start}state?after={version}")[1])["version"], version)
        self.assertEqual(self.ask("POST", start + "look", body="light")[0], 204)
        self.assertEqual(json.loads(self.ask("GET", start + "state?after=-1")[1])["look"], "light")
        self.assertIn(b' data-look="light">', self.ask("GET", start)[1])  # it opens in that look

    def test_shows_what_the_app_knows(self):
        try:
            edge = page.find_edge()
        except page.PageError as err:
            self.skipTest(str(err))
        self.app.choose_look("light")
        # Edge prints the page once nothing is on its way any more, so only the first question gets an answer.
        answers = [self.app.wait(-1)]
        self.app.wait = lambda after: answers.pop()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            done = subprocess.run([edge, "--headless=new", f"--user-data-dir={folder}", "--no-first-run", "--virtual-time-budget=3000",
                                   "--dump-dom", self.server.url], capture_output=True, timeout=60)
        shown = done.stdout.decode("utf-8", "replace")
        for text in (">Off<", "Flicks do nothing until you turn it on.", "Looking for it", "LG TV", "flickCast opens here",
                     ' data-look="light"'):
            self.assertIn(text, shown)


if __name__ == "__main__":
    unittest.main()
