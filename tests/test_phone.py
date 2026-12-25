"""Runs the real phone script against stand-in Termux commands."""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tests import motion

import flick
import settings
import tuning
from detector import Detector, Sample, Thresholds
from tests import test_laptop

FAKE = str(Path(__file__).resolve().parent / "fakes" / "fake_termux.py")
INFINIX = ["lsm6dso_acc", "lsm6dso_gyro", "lsm6dso_temp", "linear_acc", "gravity", "mn79911_ps",
           "uncali_gyro", "uncali_acc", "rot_vec", "game_rotvec"]
HOME = {"ssid": "Home", "supplicant_state": "COMPLETED", "ip": "192.0.2.50"}
RATE = 0.067  # what Termux:API really delivers


def flat(samples, offset=0.0):
    return [[s.t + offset, *s.gyro, *s.accel] for s in samples]


def one_flick(seed=1, offset=0.0):
    return flat(motion.flick(random.Random(seed), RATE), offset)


class FakeLaptop:
    ip = "127.0.0.1"

    def __init__(self, reply=(True, "ok"), takes=0.0):
        self.calls, self.reply, self.takes = [], reply, takes

    def ask(self, method, path, timeout=30):
        self.calls.append(path)
        time.sleep(self.takes)
        return self.reply


class PhoneCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.state_file = self.dir / "termux.json"
        os.environ["FAKE_TERMUX"] = str(self.state_file)
        self.set_termux()
        real = flick.command
        flick.command = lambda name, *args: [sys.executable, FAKE, name, *args]
        self.addCleanup(setattr, flick, "command", real)
        self.addCleanup(setattr, flick.SensorStream, "EXIT_WAIT", flick.SensorStream.EXIT_WAIT)
        flick.SensorStream.EXIT_WAIT = 0.1  # the stand-in never exits by itself
        for name in ("LOG_DIR", "RECORDINGS"):
            self.addCleanup(setattr, flick, name, getattr(flick, name))
            setattr(flick, name, self.dir / name.lower())

    def set_termux(self, **changes):
        state = {"screen": "2", "wifi": HOME, "sensors": INFINIX, "samples": [], "silent": False}
        self.state_file.write_text(json.dumps({**state, **changes}))

    def calls(self, name):
        path = Path(str(self.state_file) + ".calls")
        text = path.read_text() if path.exists() else ""
        return [c for c in map(json.loads, text.splitlines()) if c[0] == name]

    def play(self, laptop, **changes):
        """Run the watcher until the whole recording has been played, however slowly
        the stand-ins start, and a little longer."""
        before = len(self.calls("recording over"))
        over = []

        def until():
            if not over and len(self.calls("recording over")) > before:
                over.append(time.monotonic())
            return over and time.monotonic() - over[0] > 1

        self.watch(laptop, 40, until=until, **changes)
        self.assertTrue(over, "the recording never finished")

    def watch(self, laptop, seconds, cooldown=0.5, until=lambda: False, **changes):
        """Run the watcher for some seconds, or until something has happened."""
        self.set_termux(**changes)
        stream = flick.SensorStream("lsm6dso_gyro", "lsm6dso_acc", 20)
        self.addCleanup(stream.stop)
        watcher = flick.Watcher(stream, Detector(Thresholds()), flick.HomeWifi("Home", "127.0.0.1"),
                                laptop, cooldown=cooldown)
        watcher.AWAY_CHECK = 0.3
        stop = time.monotonic() + seconds
        real_screen_on = flick.screen_on

        class Done(Exception):
            pass

        def screen_on():
            if time.monotonic() > stop or until():
                raise Done
            return real_screen_on()

        flick.screen_on = screen_on
        try:
            with self.assertRaises(Done):
                watcher.run()
        finally:
            flick.screen_on = real_screen_on
        self.assertIsNone(stream.proc, "the sensors must be off afterwards")
        return watcher


class WatchCase(PhoneCase):
    def test_a_flick_asks_the_laptop_once(self):
        laptop = FakeLaptop()
        self.play(laptop, samples=one_flick())
        self.assertEqual(laptop.calls, ["/toggle"])
        self.assertEqual([c[-1] for c in self.calls("termux-vibrate")], ["80"])

    def test_a_failure_is_shown_on_the_phone(self):
        self.play(FakeLaptop((False, "The TV is not connected.")), samples=one_flick())
        self.assertEqual(self.calls("termux-toast")[0][-1], "The TV is not connected.")

    def test_nothing_happens_with_the_screen_off(self):
        laptop = FakeLaptop()
        self.watch(laptop, 3.5, samples=one_flick(), screen="1")
        self.assertEqual(laptop.calls, [])
        self.assertEqual(self.calls("termux-sensor"), [])

    def test_nothing_happens_on_another_network(self):
        laptop = FakeLaptop()
        self.watch(laptop, 3.5, samples=one_flick(), wifi={**HOME, "ssid": "Cafe"})
        self.assertEqual((laptop.calls, self.calls("termux-sensor")), ([], []))

    def test_works_when_the_screen_state_is_unknown(self):
        laptop = FakeLaptop()
        self.play(laptop, samples=one_flick(), screen="")
        self.assertEqual(laptop.calls, ["/toggle"])

    def test_cooldown_and_a_busy_laptop_swallow_extra_flicks(self):
        samples = one_flick(1) + one_flick(2, 2.7) + one_flick(3, 6.5)
        for laptop, cooldown in ((FakeLaptop(), 3.6), (FakeLaptop(takes=3.6), 0.0)):
            with self.subTest(cooldown=cooldown):
                self.play(laptop, cooldown=cooldown, samples=samples)
                self.assertEqual(laptop.calls, ["/toggle"] * 2)

    def test_keep_alive_leaves_the_stream_running(self):
        real = flick.Watcher.KEEP_ALIVE
        flick.Watcher.KEEP_ALIVE = 1.0
        self.addCleanup(setattr, flick.Watcher, "KEEP_ALIVE", real)
        laptop = FakeLaptop()
        self.play(laptop, samples=one_flick())
        calls = [c[1] for c in self.calls("termux-sensor")]
        self.assertGreaterEqual(calls.count("-l"), 1)
        self.assertEqual(calls.count("-s"), 1)
        self.assertEqual(laptop.calls, ["/toggle"])

    def test_a_silent_stream_is_restarted(self):
        real = flick.Watcher.STALLED
        flick.Watcher.STALLED = 0.8
        self.addCleanup(setattr, flick.Watcher, "STALLED", real)

        def restarted():
            return len([c for c in self.calls("termux-sensor") if "-s" in c]) >= 2

        self.watch(FakeLaptop(), 30, until=restarted, silent=True)
        self.assertTrue(restarted())


class EndToEndCase(PhoneCase, test_laptop.ListenerCase):
    def test_flick_starts_and_second_flick_stops_the_mirror(self):
        self.build(allowed=("127.0.0.1",))
        laptop = flick.Laptop("127.0.0.1", self.port, test_laptop.TOKEN, "127.0.0.1")
        seen = []
        real_ask = laptop.ask

        def ask(*args, **kwargs):
            reply = real_ask(*args, **kwargs)
            seen.append((reply[1], self.player.is_running()))
            return reply

        laptop.ask = ask
        self.watch(laptop, 30, samples=one_flick(1) + one_flick(2, 5.0), until=lambda: len(seen) == 2)
        self.assertEqual(seen, [("Now showing on LG TV.", True), ("Stopped.", False)])


class PartsCase(PhoneCase):
    def test_sensor_names(self):
        self.assertEqual(flick.pick_sensors(INFINIX), ("lsm6dso_gyro", "lsm6dso_acc"))
        redmi = ["ACCELEROMETER", "GYROSCOPE", "LINEARACCEL", "UNCALI_GYRO", "UNCALI_ACC"]
        self.assertEqual(flick.pick_sensors(redmi), ("GYROSCOPE", "ACCELEROMETER"))
        self.assertEqual(flick.pick_sensors(["light"]), ("", ""))

    def test_sensor_output_is_parsed(self):
        def frame(x, accel=True):
            readings = {"g": {"values": [x, 0, 0]}}
            if accel:
                readings["a"] = {"values": [0, 8, 5]}
            return json.dumps(readings, indent=2) + "\n"

        text = "{}\nA warning\n" + frame(0, accel=False) + frame(1) + frame(1) + frame(2) + "{\n  cut off\n" + frame(3)
        stream = flick.SensorStream("g", "a", 20)
        stream._parse(io.BytesIO(text.encode()), stream.samples)
        self.assertEqual([s.gyro[0] for s in stream.samples.queue], [1, 2, 3])

    def test_hidden_wifi_name_explains(self):
        self.set_termux(wifi={"ssid": "<unknown ssid>", "supplicant_state": "COMPLETED"})
        with self.assertRaises(flick.PhoneError) as ctx:
            flick.wifi_name()
        self.assertIn("Allow all the time", str(ctx.exception))

    def test_no_wifi_is_not_home(self):
        for wifi in ({"API_ERROR": "No current connection"},
                     {"ssid": "<unknown ssid>", "supplicant_state": "DISCONNECTED"}):
            self.set_termux(wifi=wifi)
            self.assertFalse(flick.HomeWifi("Home", "127.0.0.1").is_home())

    def test_a_failed_wifi_check_is_not_leaving_home(self):
        problems = []
        home = flick.HomeWifi("Home", "127.0.0.1", on_problem=problems.append)
        self.assertTrue(home.is_home())
        self.set_termux(wifi={"ssid": "<unknown ssid>", "supplicant_state": "COMPLETED"})
        home.next_check = 0
        self.assertTrue(home.is_home())
        self.assertEqual(problems, [])

    def test_a_wifi_check_that_never_worked_is_shown_once_and_retried_soon(self):
        problems = []
        self.set_termux(wifi={"ssid": "<unknown ssid>", "supplicant_state": "COMPLETED"})
        home = flick.HomeWifi("Home", "127.0.0.1", on_problem=problems.append)
        for _ in range(3):
            self.assertFalse(home.is_home())
            self.assertLess(home.next_check - time.monotonic(), 20)
            home.next_check = 0
        self.assertEqual(len(problems), 1)
        self.set_termux()
        self.assertTrue(home.is_home())

    def test_laptop_problems_explain(self):
        gone = flick.Laptop("127.0.0.1", 1, "t" * 20, "127.0.0.1").ask("POST", "/toggle")
        self.assertFalse(gone[0])
        self.assertRegex(gone[1], "listener is not running|No answer from the laptop")
        moved = flick.Laptop("127.0.0.1", 1, "t" * 20, "192.0.2.99").ask("POST", "/toggle")
        self.assertIn("This phone's IP is now 127.0.0.1", moved[1])

    def test_setup_takes_in_the_config_and_removes_the_shared_copy(self):
        shared = self.dir / "flickcast.ini"
        text = settings.EXAMPLE_CONFIG.read_text("utf8").replace("CHANGE_ME", "x" * 20)
        shared.write_text(text, "utf8")
        self.addCleanup(setattr, flick, "INCOMING_CONFIG", flick.INCOMING_CONFIG)
        flick.INCOMING_CONFIG = shared
        config = self.dir / "config.ini"
        args = type("Args", (), {"config": str(config)})
        real_check, flick.cmd_check = flick.cmd_check, lambda _: 0
        self.addCleanup(setattr, flick, "cmd_check", real_check)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(flick.cmd_setup(args), 0)
        self.assertFalse(shared.exists())
        phone = flick.load(config)["phone"]
        self.assertEqual((phone["home_ssid"], phone["gyro_sensor"], phone["accel_sensor"]),
                         ("Home", "lsm6dso_gyro", "lsm6dso_acc"))

        # Pairing again brings new addresses and a new token, but keeps the tuning.
        settings.set_config_value(config, "peak_rotation", "9.5")
        shared.write_text(text.replace("x" * 20, "y" * 20).replace("192.168.1.20", "192.168.1.77"), "utf8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(flick.cmd_setup(args), 0)
        self.assertFalse(shared.exists())
        self.assertNotIn("y" * 20, out.getvalue())
        after = flick.load(config)
        self.assertEqual((after["shared"]["token"], after["shared"]["phone_ip"]), ("y" * 20, "192.168.1.77"))
        self.assertEqual((after["phone"]["home_ssid"], after["flick"]["peak_rotation"]), ("Home", "9.5"))

    def test_setup_without_the_config_explains(self):
        self.addCleanup(setattr, flick, "INCOMING_CONFIG", flick.INCOMING_CONFIG)
        flick.INCOMING_CONFIG = self.dir / "missing.ini"
        with self.assertRaises(flick.PhoneError) as ctx:
            flick.cmd_setup(type("Args", (), {"config": str(self.dir / "config.ini")}))
        self.assertIn("termux-setup-storage", str(ctx.exception))
        self.assertFalse((self.dir / "config.ini").exists())

    def test_check_skips_sensors_that_are_in_use(self):
        config = self.dir / "config.ini"
        config.write_text(settings.EXAMPLE_CONFIG.read_text("utf8").replace("CHANGE_ME", "x" * 20)
                          .replace("laptop_ip = 192.168.1.10", "laptop_ip = 127.0.0.1")
                          .replace("home_ssid =", "home_ssid = Home"), "utf8")

        def in_use():
            raise flick.AlreadyRunning("busy")

        self.addCleanup(setattr, flick, "only_one", flick.only_one)
        flick.only_one = in_use
        with contextlib.redirect_stdout(io.StringIO()) as out:
            flick.cmd_check(type("Args", (), {"config": str(config)}))
        self.assertIn("Sensors  SKIP", out.getvalue())
        self.assertIn("Wi-Fi    OK    Home", out.getvalue())

    def test_log_then_suggest(self):
        config = self.dir / "config.ini"
        config.write_text(settings.EXAMPLE_CONFIG.read_text("utf8").replace("gyro_sensor =", "gyro_sensor = g")
                          .replace("accel_sensor =", "accel_sensor = a"), "utf8")
        # The cues come 3 and 7 seconds after the first reading; each flick peaks
        # 1.3 s into its own recording.
        first_reading = [[0, 0, 0, 0, 0, 8, 5]]
        self.set_termux(samples=first_reading + one_flick(1, 2.6) + one_flick(2, 6.6))
        args = type("Args", (), {"config": str(config), "kind": "flick", "count": 2, "files": [], "save": True})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            flick.cmd_log(args)
            flick.cmd_suggest(args)
        self.assertIn("Suggested settings: catches 2 of 2 flicks", out.getvalue())
        self.assertNotEqual(flick.build_thresholds(flick.load(config)), Thresholds())


class TuningCase(unittest.TestCase):
    def recordings(self, make=motion.flick):
        flicks = [make(random.Random(100 + i), RATE) for i in range(10)]
        other = [f(random.Random(200 + i), RATE) for i in range(3) for f in motion.HANDLING]
        return flicks, other

    def test_suggestion_separates_flicks_from_handling(self):
        flicks, other = self.recordings()
        result = tuning.score(flicks, other, tuning.suggest(flicks, other)[0])
        self.assertGreaterEqual(result.caught, 9)
        self.assertEqual(result.false_alarms, 0)

    def test_finds_the_axis_of_an_unusual_flick(self):
        def sideways(rng, every):  # the phone's x motion shows up on z
            return [Sample(s.t, (s.gyro[1], s.gyro[2], -s.gyro[0]), s.accel) for s in motion.flick(rng, every)]

        self.assertEqual(tuning.suggest(self.recordings(sideways)[0], [])[0].axis, "z")

    def test_missed_cues_do_not_loosen_the_result(self):
        flicks, other = self.recordings()
        good, none = tuning.suggest(flicks, other)
        shifts = [motion.simulate(random.Random(i), 60, [(1.0, 0.3, (-4.5, 1, 1))], 2.6, RATE) for i in (1, 2)]
        better, weak = tuning.suggest(flicks[:8] + shifts, other)
        self.assertEqual((none, weak), (0, 2))
        self.assertGreater(better.peak_rotation, 0.85 * good.peak_rotation)

    def test_weak_flicks_lower_the_bar(self):
        def weak(rng, every):
            return [Sample(s.t, tuple(g * 0.45 for g in s.gyro), s.accel) for s in motion.flick(rng, every)]

        flicks, _ = self.recordings(weak)
        better, _ = tuning.suggest(flicks, [])
        self.assertLess(better.peak_rotation, Thresholds().peak_rotation)
        self.assertGreater(tuning.score(flicks, [], better).caught, tuning.score(flicks, [], Thresholds()).caught)

    def test_saved_settings_read_back_the_same(self):
        flicks, other = self.recordings()
        better, _ = tuning.suggest(flicks, other)
        self.assertEqual(Thresholds.from_section(tuning.as_settings(better)), better)


if __name__ == "__main__":
    unittest.main()
