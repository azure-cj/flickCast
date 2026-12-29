"""Keep a wireless adb connection to the phone, and explain it when that fails."""

import logging
import re
import socket
import subprocess
import tempfile
import time

log = logging.getLogger("flickcast.adb")

NO_WINDOW = subprocess.CREATE_NO_WINDOW


class AdbError(Exception):
    """adb could not reach the phone. The message says what to do about it."""


class Adb:
    def __init__(self, command, phone_ip, port=5555, phone_serial=""):
        self.command = list(command)
        self.phone_ip = phone_ip
        self.port = port
        self.phone_serial = phone_serial
        self.waiting_for_approval = False
        self.serial = f"{phone_ip}:{port}"

    def run(self, *args, timeout=5, send=""):
        """Run adb and return (exit code, output). Exit code None means it timed out.
        "send" is text for the command to read."""
        code, output = self._run(args, timeout, send)
        return code, output.decode("utf-8", "replace").strip()

    def _run(self, args, timeout, send=""):
        """Output goes to a temp file, not a pipe: the first adb command starts a
        background server that would inherit the pipe and keep it open forever.
        """
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as given:
            given.write(send.encode())
            given.seek(0)
            proc = subprocess.Popen(
                self.command + list(args),
                stdin=given, stdout=out, stderr=subprocess.STDOUT,
                creationflags=NO_WINDOW,
            )
            try:
                code = proc.wait(timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                code = None
            out.seek(0)
            return code, out.read()

    @staticmethod
    def server_runs():
        """Whether adb's background program is there. Every command except this one would start it."""
        try:
            socket.create_connection(("127.0.0.1", 5037), 0.3).close()
            return True
        except OSError:
            return False

    def start_server(self):
        code, output = self.run("start-server", timeout=20)
        if code != 0:
            raise AdbError(f"adb could not start on the laptop: {output or 'no answer'}")

    def wakefulness(self, timeout=2.5):
        """'Awake', 'Asleep', 'Dozing' or 'Dreaming'; None if the phone did not answer.

        This doubles as the health check: a stale connection cannot answer it.
        """
        code, output = self.run(
            "-s", self.serial, "shell", "dumpsys power | grep mWakefulness=", timeout=timeout
        )
        match = re.search(r"mWakefulness=(\w+)", output)
        if code != 0 or not match:
            return None
        self.waiting_for_approval = False
        return match.group(1)

    def battery(self):
        """The phone's battery in percent, or None if the phone did not answer."""
        _, output = self.run("-s", self.serial, "shell", "dumpsys battery | grep level:")
        level = re.search(r"level: (\d+)", output)
        return int(level.group(1)) if level else None

    def picture(self):
        """What is on the phone's screen now, as a PNG file, or None."""
        code, output = self._run(("-s", self.serial, "exec-out", "screencap", "-p"), timeout=8)
        return output if code == 0 and output.startswith(b"\x89PNG") else None

    def usb_devices(self):
        """[(serial, state)] for phones on a cable, not wireless ones."""
        return [(s, state) for s, state in self._devices() if ":" not in s and "._adb" not in s]

    def _devices(self):
        _, output = self.run("devices", timeout=5)
        return re.findall(r"^(\S+)\t(\w+)", output, re.MULTILINE)

    def everything(self):
        """{serial: (state, model)} for all devices that adb knows, on a cable or not."""
        _, output = self.run("devices", "-l", timeout=5)
        rows = re.findall(r"^(\S+)[ \t]+(device|offline|unauthorized|authorizing|connecting|recovery)\b(.*)$", output, re.MULTILINE)
        models = [re.search(r"model:(\S+)", more) for _, _, more in rows]
        return {serial: (state, model.group(1).replace("_", " ") if model else "")
                for (serial, state, _), model in zip(rows, models)}

    def is_ours(self, serial):
        """Whether this is another link to the paired phone: its cable, or Android's own Wireless debugging."""
        return bool(self.phone_serial) and (serial == self.phone_serial or serial.startswith(f"adb-{self.phone_serial}-"))

    def enable_wireless(self, link):
        """Make the phone listen on Wi-Fi, over a link that works. Lasts until it restarts."""
        code, output = self.run("-s", link, "tcpip", str(self.port), timeout=5)
        if code != 0:
            raise AdbError(f"The phone refused to turn on wireless adb: {output or 'no answer'}")

    def port_open(self, timeout=1.5):
        """Ask the port directly: adb itself can take 20 s to notice nobody is there.

        Under a second would be too short: one lost packet is resent only after that.
        """
        try:
            socket.create_connection((self.phone_ip, self.port), timeout).close()
            return True
        except OSError:
            return False

    def reopen_port(self):
        """After a restart the phone stops listening. Fix that over USB, or over
        Android's own Wireless debugging if it is paired and on."""
        if not self.phone_serial:
            return False
        found = [(s, state) for s, state in self._devices() if self.is_ours(s)]
        links = [s for s, state in found if state == "device"]
        if not links:
            if any(state == "unauthorized" for _, state in found):
                raise AdbError(self.explain("unauthorized"))
            return False
        log.info("Turning wireless adb back on through %s", links[0])
        self.enable_wireless(links[0])
        deadline = time.monotonic() + 6
        while not self.port_open():
            if time.monotonic() > deadline:
                return False
            time.sleep(0.2)
        return True

    def connect(self, timeout=5):
        """Return None when connected, or the reason it failed.

        Disconnects first, because adb answers "already connected" for a dead link
        too. It also reports failure with exit code 0, so only the text counts.
        """
        self.run("disconnect", self.serial, timeout=3)
        code, output = self.run("connect", self.serial, timeout=timeout)
        self.waiting_for_approval = "authenticat" in output
        if re.match(r"(already )?connected to ", output):
            return None
        return output if code is not None and output else "timed out"

    def refresh(self):
        """Quietly bring the link back if possible. Returns whether it is up."""
        if self.wakefulness() is not None:
            return True
        if self.waiting_for_approval:
            return False  # each new try would pop up the phone's prompt again
        return self.port_open(timeout=3) and self.connect() is None

    def wait_for_approval(self, seconds=60):
        """Give the user time to tap Allow. Returns whether the phone is connected."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if self.wakefulness():
                return True
            time.sleep(1)
        # An approval given on another link only counts for a new connection.
        return self.connect() is None

    def ensure_connected(self, phone_is_here=False):
        """Return the phone's wakefulness, reconnecting first if the link dropped.

        phone_is_here: the phone was just heard from, so silence means adb is off.
        """
        state = self.wakefulness()
        if state:
            return state

        log.info("No live adb connection to %s, reconnecting", self.serial)
        if not self.port_open() and not self.reopen_port():
            if phone_is_here:
                raise AdbError(
                    "Wireless adb is off on the phone, usually because it restarted. "
                    "Plug it into the laptop by USB once and try again."
                )
            raise AdbError(
                f"No answer from {self.serial}. The phone's IP address changed, it left the "
                "Wi-Fi, or it restarted (then plug it in by USB once)."
            )
        reason = self.connect()
        if reason is None:
            state = self.wakefulness(timeout=5)
            if state:
                return state
            _, reason = self.run("-s", self.serial, "get-state", timeout=3)
        raise AdbError(self.explain(reason))

    @staticmethod
    def explain(reason):
        text = reason.lower()
        if "unauthorized" in text or "authenticat" in text or "authorizing" in text:
            return (
                "The phone has not approved this laptop. Unlock it, tick \"Always allow from this "
                "computer\" on the debugging prompt, and tap Allow."
            )
        if not text or "timed out" in text or "offline" in text or "failed to connect" in text:
            return "The phone's adb is not responding. Turn USB debugging off and on, then try again."
        return f"adb could not reach the phone: {reason}"
