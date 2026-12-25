"""flickCast on the phone: watch for a flick and tell the laptop. Runs in Termux.

    python flick.py setup       first run: take in config.ini, Wi-Fi and sensors
    python flick.py check       test every part and say what to fix
    python flick.py send        toggle the TV now, without a flick
    python flick.py log flick   record 10 flicks, on cue
    python flick.py log other   record a minute of ordinary handling
    python flick.py suggest     work out thresholds from the recordings
    python flick.py run         wait for flicks (what runs in the background)
"""

import argparse
import contextlib
import csv
import ctypes
import http.client
import json
import logging
import logging.handlers
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))

import tuning  # noqa: E402
from detector import Detector, Sample, Thresholds  # noqa: E402
from settings import (  # noqa: E402
    DEFAULT_CONFIG, ROOT, ConfigError,
    number, read_config, require_ip, require_token, set_config_value,
)

try:
    import fcntl
except ImportError:  # only Windows, where the tests run
    fcntl = None

LOG_DIR = ROOT / "logs"
RECORDINGS = ROOT / "recordings"
INCOMING_CONFIG = Path("/sdcard/Download/flickcast.ini")  # put there by "listener.py pair"

log = logging.getLogger("flickcast")


class PhoneError(Exception):
    """Something on the phone needs fixing. The message says what."""


class AlreadyRunning(PhoneError):
    pass


# --- Termux -----------------------------------------------------------------


def command(name, *args):
    return [name, *args]


def termux(name, *args, timeout=10):
    """Run a Termux command and return its output."""
    try:
        done = subprocess.run(
            command(name, *args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=timeout,
        )
    except FileNotFoundError:
        raise PhoneError(f"{name} is missing. Run: pkg install termux-api") from None
    except subprocess.TimeoutExpired:
        raise PhoneError(
            f"{name} did not answer. Is the Termux:API app installed, and is its battery "
            "use set to unrestricted?"
        ) from None
    return done.stdout.decode("utf-8", "replace").strip()


def termux_json(name, *args):
    output = termux(name, *args)
    try:
        return json.loads(output)
    except ValueError:
        raise PhoneError(f"{name} gave an unexpected answer: {output[:200] or 'nothing'}") from None


def system_property(name):
    """Read an Android system property, without starting a process if possible."""
    try:
        value = ctypes.create_string_buffer(92)  # PROP_VALUE_MAX
        getattr(ctypes.CDLL(None), "__system_property_get")(name.encode(), value)
        if value.value:
            return value.value.decode("ascii", "replace")
    except (OSError, AttributeError, TypeError):
        pass  # not Android's libc
    try:
        return termux("/system/bin/getprop", name, timeout=3)
    except PhoneError:
        return ""


def screen_on():
    """True, False, or None if this phone doesn't say.

    Android keeps this property for its own tracing: 1 is off, 2 is on, 3 and 4
    are always-on display. When it is missing, the laptop's check over adb decides.
    """
    value = system_property("debug.tracing.screen_state")
    return value == "2" if value.isdigit() and value != "0" else None


def pick_sensors(names):
    """The plain gyroscope and accelerometer out of everything the phone lists.

    termux-sensor matches parts of names, so "gyro" could select the
    uncalibrated one. Exact names avoid that.
    """
    def best(word, avoid):
        matches = [n for n in names if word in n.lower() and not any(a in n.lower() for a in avoid)]
        return min(matches, key=len) if matches else ""

    return best("gyro", ("uncal",)), best("acc", ("uncal", "linear"))


def list_sensors():
    return termux_json("termux-sensor", "-l").get("sensors", [])


class SensorStream:
    """Samples from "termux-sensor", put on a queue as they arrive.

    Termux:API has only one sensor stream for the whole phone, so nothing else may
    use termux-sensor while this runs.
    """

    EXIT_WAIT = 2.0

    def __init__(self, gyro, accel, every_ms):
        self.gyro, self.accel, self.every_ms = gyro, accel, every_ms
        self.samples = queue.Queue()
        self.proc = None
        self.started = 0.0

    def start(self):
        self._cleanup()  # a stream left over from a crash would block this one
        self.samples = queue.Queue()
        self.started = time.monotonic()
        try:
            self.proc = subprocess.Popen(
                command("termux-sensor", "-s", f"{self.gyro},{self.accel}", "-d", str(int(self.every_ms))),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except FileNotFoundError:
            raise PhoneError("termux-sensor is missing. Run: pkg install termux-api") from None
        threading.Thread(target=self._read, args=(self.proc, self.samples), daemon=True).start()

    def stop(self):
        if self.proc is None:
            return
        # Cleaning up first matters: once the client is gone, Termux:API can think
        # there is nothing to clean and leave the sensors running.
        self._cleanup()
        try:
            self.proc.wait(self.EXIT_WAIT)
        except subprocess.TimeoutExpired:
            # Not SIGTERM: termux-sensor would answer that with a late cleanup of
            # its own, which can switch off the next stream.
            with contextlib.suppress(OSError):
                if hasattr(os, "killpg"):
                    os.killpg(self.proc.pid, signal.SIGKILL)
                else:
                    self.proc.kill()
            self.proc.wait()
        self.proc = None

    @staticmethod
    def keep_alive():
        """Android may freeze Termux:API 30 minutes after its last command. Listing the
        sensors counts as one, and leaves the stream alone."""
        with contextlib.suppress(OSError):
            subprocess.Popen(command("termux-sensor", "-l"), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @staticmethod
    def _cleanup():
        try:
            termux("termux-sensor", "-c", timeout=5)
        except PhoneError as err:
            log.warning("%s", err)

    def _read(self, proc, samples):
        with proc.stdout as output:
            self._parse(output, samples)

    def _parse(self, output, samples):
        lines, last = [], None
        for raw in output:
            now = time.monotonic()
            line = raw.decode("utf-8", "replace").rstrip()
            lines = [line] if line == "{" else lines + [line]
            if line != "}":
                continue
            try:
                frame = json.loads("\n".join(lines))
                gyro = tuple(float(v) for v in frame[self.gyro]["values"][:3])
                accel = tuple(float(v) for v in frame[self.accel]["values"][:3])
            except (ValueError, KeyError, TypeError):
                continue  # the first frames come before both sensors have reported
            # Frames come faster than the sensors update. Repeats carry no news.
            if (gyro, accel) != last and len(gyro) == len(accel) == 3:
                last = (gyro, accel)
                samples.put(Sample(now, gyro, accel))


# --- where am I, and who do I tell ------------------------------------------


def local_ip(towards):
    """This phone's address on the way to the laptop. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((towards, 9))
            return probe.getsockname()[0]
        except OSError:
            return ""


def wifi_name():
    """The Wi-Fi network's name, or '' when not on Wi-Fi."""
    info = termux_json("termux-wifi-connectioninfo")
    name = str(info.get("ssid") or "").strip('"')
    if name == "<unknown ssid>" and info.get("supplicant_state") == "COMPLETED":
        raise PhoneError(
            "Android is hiding the Wi-Fi name. Turn Location on, and set the Termux:API app's "
            "location permission to 'Allow all the time'."
        )
    return "" if name == "<unknown ssid>" else name


class HomeWifi:
    """Whether the phone is on the home network.

    Asking for the network name takes about a second, so that only happens when
    the phone's address changes, and every 10 minutes.
    """

    RECHECK = 600
    RETRY = 15

    def __init__(self, names, laptop_ip, on_problem=lambda message: None):
        self.names = {n.strip() for n in names.split(",") if n.strip()}
        if not self.names:
            raise ConfigError("home_ssid in config.ini is empty. Run: python flick.py setup")
        self.laptop_ip = laptop_ip
        self.on_problem = on_problem
        self.address = None
        self.next_check = 0.0
        self.home = False
        self.complained = False

    def is_home(self):
        address = local_ip(self.laptop_ip)
        if address == self.address and time.monotonic() < self.next_check:
            return self.home
        was_home, first = self.home, self.address is None
        wait = self.RECHECK
        try:
            self.home = bool(address) and wifi_name() in self.names
            self.complained = False
        except PhoneError as err:
            # No answer is not the same as another network. With the same address
            # as before, it is still the same place.
            self.home = self.home and address == self.address
            log.warning("%s", err)
            if not self.home:
                wait = self.RETRY
                if not self.complained:
                    self.on_problem(str(err))
                self.complained = True
        self.address, self.next_check = address, time.monotonic() + wait
        if first or self.home != was_home:
            log.info("On home Wi-Fi, watching for flicks" if self.home else "Not on home Wi-Fi, waiting")
        return self.home


class Laptop:
    def __init__(self, ip, port, token, phone_ip):
        self.ip, self.port, self.token, self.phone_ip = ip, port, token, phone_ip

    def ask(self, method, path, timeout=30):
        """Returns (ok, message). Starting the mirror can take a few seconds."""
        conn = http.client.HTTPConnection(self.ip, self.port, timeout=3)
        try:
            conn.connect()
            conn.sock.settimeout(timeout)
            conn.request(method, path, headers={"Authorization": f"Bearer {self.token}"})
            body = json.loads(conn.getresponse().read())
            return bool(body["ok"]), str(body["message"])
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as err:
            return False, self._explain(err)
        finally:
            conn.close()

    def _explain(self, err):
        if isinstance(err, ConnectionRefusedError):
            reason = f"The laptop is on, but the flickCast listener is not running on {self.ip}:{self.port}."
        elif isinstance(err, OSError):
            reason = f"No answer from the laptop at {self.ip}. Is it awake, and is laptop_ip still right?"
        else:
            reason = f"The laptop at {self.ip} sent an answer that makes no sense: {err!r}"
        address = local_ip(self.ip)
        if address and address != self.phone_ip:
            # The laptop's firewall rule names the old address, so the laptop may
            # never see the request and can't explain this itself.
            reason = (
                f"This phone's IP is now {address}, not {self.phone_ip}. Update phone_ip in config.ini "
                f"on both devices, then restart flickCast on both. ({reason})"
            )
        return reason


def tell_user(ok, message):
    """Buzz, and show the message if something failed. Never waits."""
    calls = [("termux-vibrate", "-f", "-d", "80" if ok else "400")]
    if not ok:
        calls.append(("termux-toast", "-g", "top", message))
    for call in calls:
        with contextlib.suppress(OSError):
            subprocess.Popen(command(*call), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)


# --- the watcher ------------------------------------------------------------


class Watcher:
    SCREEN_CHECK = 1.0
    AWAY_CHECK = 15.0
    STALLED = 5.0
    KEEP_ALIVE = 10 * 60

    def __init__(self, stream, detector, wifi, laptop, cooldown=4.0, feedback=True):
        self.stream, self.detector, self.wifi, self.laptop = stream, detector, wifi, laptop
        self.cooldown, self.feedback = cooldown, feedback
        self.sending = threading.Event()
        self.ready_at = float("-inf")
        self.stalls = 0
        self.last_sample = self.last_keep_alive = 0.0

    def run(self):
        try:
            while True:
                if screen_on() is False:
                    self.stream.stop()
                    time.sleep(self.SCREEN_CHECK)
                    continue
                if not self.wifi.is_home():
                    self.stream.stop()
                    time.sleep(self.AWAY_CHECK)
                    continue
                if self.stream.proc is None:
                    self.detector.reset()
                    self.stream.start()
                    self.last_keep_alive = self.stream.started
                self.watch(self.SCREEN_CHECK)
        finally:
            self.stream.stop()

    def watch(self, seconds):
        """Go through the samples that arrive in the next second."""
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0:
            try:
                sample = self.stream.samples.get(timeout=left)
            except queue.Empty:
                break
            self.last_sample = sample.t
            self.stalls = 0
            burst = self.detector.feed(sample)
            if burst:
                self.on_flick(burst)
            elif self.detector.last_reason:
                log.debug("Not a flick: %s", self.detector.last_reason)
                self.detector.last_reason = ""
        now = time.monotonic()
        heard = max(self.stream.started, self.last_sample)  # repeats of old data don't count
        if now - heard > self.STALLED:
            self.stalls += 1
            log.warning("No sensor data for %.0f s, restarting the stream", now - heard)
            self.stream.stop()
            if self.stalls % 3 == 0:
                message = "Termux:API stopped sending sensor data. Open the Termux:API app once, and check its battery setting."
                log.error(message)
                tell_user(False, message)
                time.sleep(30)
        elif now - self.last_keep_alive > self.KEEP_ALIVE:
            self.last_keep_alive = now
            self.stream.keep_alive()

    def on_flick(self, burst):
        log.info("Flick: %.1f rad/s, %.0f degrees in %.0f ms", burst.peak, burst.angle, burst.duration_ms)
        if self.sending.is_set() or time.monotonic() < self.ready_at:
            log.info("Ignored: too soon after the last one")
            return
        if screen_on() is False:
            log.info("Ignored: the screen is off")
            return
        self.sending.set()
        threading.Thread(target=self._send, daemon=True).start()

    def _send(self):
        began = time.monotonic()
        try:
            ok, message = self.laptop.ask("POST", "/toggle")
            log.log(logging.INFO if ok else logging.WARNING, "%s (%.1f s)", message, time.monotonic() - began)
            if self.feedback:
                tell_user(ok, message)
        finally:
            self.ready_at = time.monotonic() + self.cooldown
            self.sending.clear()


# --- commands ---------------------------------------------------------------


@contextlib.contextmanager
def only_one():
    """There is one sensor stream, so there can be one of these programs."""
    LOG_DIR.mkdir(exist_ok=True)
    with open(LOG_DIR / "flick.lock", "w") as lock:
        if fcntl:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise AlreadyRunning(
                    "flickCast is already running on this phone. Stop it first: pkill -f flick.py"
                ) from None
        yield


def load(path):
    return read_config(path, "Run: python flick.py setup")


def build_laptop(parser):
    return Laptop(
        require_ip(parser, "laptop_ip"), int(number(parser, "shared", "port", 8765)),
        require_token(parser), require_ip(parser, "phone_ip"),
    )


def build_stream(parser):
    gyro = parser.get("phone", "gyro_sensor", fallback="").strip()
    accel = parser.get("phone", "accel_sensor", fallback="").strip()
    if not gyro or not accel:
        raise ConfigError("gyro_sensor or accel_sensor in config.ini is empty. Run: python flick.py setup")
    return SensorStream(gyro, accel, number(parser, "phone", "sensor_ms", 20))


def build_thresholds(parser):
    try:
        return Thresholds.from_section(parser["flick"])
    except ValueError as err:
        raise ConfigError(f"[flick] in config.ini: {err}") from None


def cmd_setup(args):
    path = Path(args.config)
    try:
        if not path.exists():
            shutil.copyfile(INCOMING_CONFIG, path)
            print(f"Took in {INCOMING_CONFIG}.")
        elif INCOMING_CONFIG.exists():
            # Paired again. Keep this phone's own Wi-Fi, sensor and flick settings.
            incoming = load(INCOMING_CONFIG)
            for key in ("token", "laptop_ip", "phone_ip", "port"):
                set_config_value(path, key, incoming.get("shared", key))
            print(f"Took the token and addresses from {INCOMING_CONFIG}.")
    except OSError:
        raise PhoneError(
            f"{INCOMING_CONFIG} can't be read. Run 'termux-setup-storage' here and tap Allow, and "
            "'python laptop\\listener.py pair' on the laptop."
        ) from None
    # Other apps can read the Download folder, and the file holds the token.
    with contextlib.suppress(OSError):
        INCOMING_CONFIG.unlink(missing_ok=True)
    if hasattr(os, "chmod"):
        os.chmod(path, 0o600)

    parser = load(path)
    if not parser.get("phone", "home_ssid", fallback="").strip():
        name = wifi_name()
        if not name:
            raise PhoneError("Connect the phone to your home Wi-Fi and run this again.")
        set_config_value(path, "home_ssid", name)
        print(f"Home Wi-Fi is '{name}'.")
    gyro, accel = pick_sensors(list_sensors())
    if not gyro or not accel:
        raise PhoneError("This phone lists no gyroscope or no accelerometer. See: termux-sensor -l")
    set_config_value(path, "gyro_sensor", gyro)
    set_config_value(path, "accel_sensor", accel)
    print(f"Sensors are '{gyro}' and '{accel}'.\n")
    return cmd_check(args)


def cmd_check(args):
    parser = load(args.config)
    build_thresholds(parser)
    failed = []

    def report(name, test):
        try:
            print(f"{name:8} OK    {test()}")
        except AlreadyRunning:
            print(f"{name:8} SKIP  flickCast is running and using them. See logs/flick.log")
        except (PhoneError, ConfigError) as err:
            failed.append(name)
            print(f"{name:8} FAIL  {err}")

    def wifi():
        home = HomeWifi(parser.get("phone", "home_ssid", fallback=""), require_ip(parser, "laptop_ip"))
        name = wifi_name()
        if name not in home.names:
            raise PhoneError(f"On '{name or 'no Wi-Fi'}', but home_ssid is {', '.join(sorted(home.names))}.")
        return name

    def screen():
        state = screen_on()
        return "can be read here" if state else "can't be read here, so the laptop will check it"

    def sensors():
        with only_one():
            stream = build_stream(parser)
            stream.start()
            try:
                stream.samples.get(timeout=10)
                time.sleep(3)
                rate = stream.samples.qsize() / 3
            except queue.Empty:
                raise PhoneError(
                    "No sensor data in 10 seconds. Open the Termux:API app once and try again."
                ) from None
            finally:
                stream.stop()
        if rate < 8:
            raise PhoneError(f"Only {rate:.0f} new readings a second. A flick needs about 15.")
        return f"{rate:.0f} new readings a second"

    def laptop():
        ok, message = build_laptop(parser).ask("GET", "/status", timeout=5)
        if not ok:
            raise PhoneError(message)
        return message

    report("Wi-Fi", wifi)
    report("Screen", screen)
    report("Sensors", sensors)
    report("Laptop", laptop)
    return 1 if failed else 0


def cmd_send(args):
    ok, message = build_laptop(load(args.config)).ask("POST", "/toggle")
    print(message)
    return 0 if ok else 1


def cmd_run(args):
    LOG_DIR.mkdir(exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(
        LOG_DIR / "flick.log", maxBytes=300_000, backupCount=1, encoding="utf-8"
    )]
    if sys.stdout.isatty() or args.verbose:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)-7s %(message)s")
    # So that "pkill" also switches the sensors off.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        with only_one():
            parser = load(args.config)
            laptop = build_laptop(parser)
            feedback = parser.get("phone", "feedback", fallback="yes").strip().lower() != "no"
            wifi = HomeWifi(
                parser.get("phone", "home_ssid", fallback=""), laptop.ip,
                on_problem=lambda message: feedback and tell_user(False, message),
            )
            watcher = Watcher(
                build_stream(parser), Detector(build_thresholds(parser)), wifi, laptop,
                cooldown=number(parser, "phone", "cooldown_seconds", 4), feedback=feedback,
            )
            subprocess.run(command("termux-wake-lock"), check=False)
            if screen_on() is None:
                log.warning("This phone doesn't say whether its screen is on. The laptop will check instead.")
            watcher.run()
    except (PhoneError, ConfigError) as err:
        log.error("%s", err)
        return 1
    except FileNotFoundError as err:
        log.error("%s is missing. Is this running in Termux?", err.filename)
        return 1


def record(stream, seconds, on_tick):
    """Collect (sample, cue) pairs. on_tick(elapsed) prints prompts and returns the cue."""
    stream.start()
    rows = []
    try:
        try:
            first = stream.samples.get(timeout=10)
        except queue.Empty:
            raise PhoneError("No sensor data. Run: python flick.py check") from None
        began = first.t
        while (elapsed := time.monotonic() - began) < seconds:
            cue = on_tick(elapsed)
            with contextlib.suppress(queue.Empty):
                rows.append((stream.samples.get(timeout=0.1), cue))
    finally:
        stream.stop()
    return rows


def cmd_log(args):
    parser = load(args.config)
    shown = [0]
    if args.kind == "flick":
        every, lead = 4.0, 3.0
        seconds = lead + every * args.count
        print(f"Hold the phone as you would facing the TV. Flick it once each time you see NOW, "
              f"{args.count} times.")

        def on_tick(elapsed):
            cue = 0 if elapsed < lead else int((elapsed - lead) // every) + 1
            if cue > shown[0]:
                shown[0] = cue
                print(f"\a  {cue:2} of {args.count}  NOW", flush=True)
            return cue
    else:
        seconds = args.seconds
        print(f"For {seconds} seconds, handle the phone as usual but don't flick it: pocket it and take "
              "it out, put it down and pick it up, walk, turn it sideways, show it to someone.")

        def on_tick(elapsed):
            left = int(seconds - elapsed) // 10 * 10
            if left != shown[0]:
                shown[0] = left
                print(f"  {left + 10} s left", flush=True)
            return 0

    with only_one():
        rows = record(build_stream(parser), seconds, on_tick)
    RECORDINGS.mkdir(exist_ok=True)
    path = RECORDINGS / f"{args.kind}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(tuning.COLUMNS)
        for sample, cue in rows:
            writer.writerow([f"{v:.4f}" for v in (sample.t, *sample.gyro, *sample.accel)] + [cue])
    span = rows[-1][0].t - rows[0][0].t if len(rows) > 1 else 0
    print(f"Saved {len(rows)} readings to {path}" + (f", {len(rows) / span:.0f} a second." if span else "."))


def cmd_suggest(args):
    parser = load(args.config)
    paths = sorted(Path(p) for p in args.files) if args.files else sorted(RECORDINGS.glob("*.csv"))
    flicks, other = tuning.load(paths)
    if not flicks:
        raise PhoneError("No recorded flicks. Run: python flick.py log flick")
    current = build_thresholds(parser)
    better, weak = tuning.suggest(flicks, other)
    print(f"{len(flicks)} recorded flicks, {sum(tuning.seconds(o) for o in other):.0f} s of other handling.\n")
    print(f"Settings now:       {tuning.score(flicks, other, current)}")
    print(f"Suggested settings: {tuning.score(flicks, other, better)}\n")
    if weak:
        print(f"{weak} of the flicks were much weaker than the rest or missing, and were left out.\n")
    for name, value in tuning.as_settings(better).items():
        print(f"{name} = {value}")
    if not other:
        print("\nThere is no ordinary handling to compare with. Run: python flick.py log other")
    if args.save:
        for name, value in tuning.as_settings(better).items():
            set_config_value(args.config, name, value)
        print(f"\nSaved to {args.config}. Start flickCast again to use them: "
              "nohup sh ~/.termux/boot/flickcast.sh >/dev/null 2>&1 &")
    else:
        print("\nAdd --save to put these in config.ini.")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to config.ini")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup").set_defaults(func=cmd_setup)
    commands.add_parser("check").set_defaults(func=cmd_check)
    commands.add_parser("send").set_defaults(func=cmd_send)
    run = commands.add_parser("run")
    run.set_defaults(func=cmd_run)
    run.add_argument("--verbose", action="store_true", help="also say why other motion was not a flick")
    record_parser = commands.add_parser("log")
    record_parser.set_defaults(func=cmd_log)
    record_parser.add_argument("kind", choices=("flick", "other"))
    record_parser.add_argument("--count", type=int, default=10, help="how many flicks")
    record_parser.add_argument("--seconds", type=int, default=60, help="how long to record handling")
    suggest = commands.add_parser("suggest")
    suggest.set_defaults(func=cmd_suggest)
    suggest.add_argument("files", nargs="*", help="recordings to use (default: all of them)")
    suggest.add_argument("--save", action="store_true", help="write the result to config.ini")
    args = parser.parse_args()
    try:
        return args.func(args) or 0
    except (ConfigError, PhoneError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
