"""Turns the listener on and off, and tells whether it runs. Windows runs it as a scheduled task,
so that it goes on when the app is closed."""

import http.client
import json
import re
import socket
import subprocess
import time

TASK = "flickCast"
NO_WINDOW = subprocess.CREATE_NO_WINDOW

ON, OFF, TAKEN = "on", "off", "taken"


class SwitchError(Exception):
    """flickCast did not turn on or off. The message says why."""


def schtasks(*args):
    done = subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace",
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return done.returncode, done.stdout


class Switch:
    def __init__(self, port, token, log_file, tasks=schtasks):
        self.port, self.token, self.log_file, self.tasks = port, token, log_file, tasks

    def ask(self, method, path, timeout=5):
        """(status, answer) from the listener, or None if nothing answers there."""
        try:  # an open port answers at once here, while a closed one takes Windows two seconds
            socket.create_connection(("127.0.0.1", self.port), 0.3).close()
        except OSError:
            return None
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(method, path, headers={"Authorization": f"Bearer {self.token}"})
            reply = conn.getresponse()
            if reply.getheader("Server", "").strip() != "flickCast":
                return 0, {}
            return reply.status, json.loads(reply.read())
        except (OSError, http.client.HTTPException, ValueError):
            return 0, {}
        finally:
            conn.close()

    def look(self):
        """ON, OFF, or TAKEN if another program has the port. A listener that refuses us is on too:
        the token in config.ini was changed after it started."""
        answer = self.ask("GET", "/status")
        return OFF if answer is None else ON if answer[0] else TAKEN

    def installed(self):
        """None without the task. Otherwise whether it also starts at login."""
        code, text = self.tasks("/query", "/tn", TASK, "/xml")
        if code:
            return None
        trigger = re.search(r"<LogonTrigger>(.*?)</LogonTrigger>", text, re.DOTALL)
        return bool(trigger) and "<Enabled>false</Enabled>" not in trigger.group(1)

    def turn_on(self, patience=25):
        try:
            begin = self.log_file.stat().st_size
        except OSError:
            begin = 0
        code, _ = self.tasks("/run", "/tn", TASK)
        if code:
            raise SwitchError("Windows could not start flickCast. Run install.ps1 again, as in step 4 of the README.")
        until = time.monotonic() + patience
        while self.look() != ON:
            problem = self._problem_since(begin)
            if problem:
                raise SwitchError(problem)
            if time.monotonic() > until:
                raise SwitchError(f"flickCast did not start within {patience:g} seconds. logs\\listener.log may say why.")
            time.sleep(0.2)

    def _problem_since(self, begin):
        """The listener ends right after an error at the start, and only its log says which."""
        try:
            with open(self.log_file, "rb") as file:
                size = file.seek(0, 2)
                file.seek(begin if begin <= size else 0)  # smaller: a new file was begun
                text = file.read().decode("utf-8", "replace")
        except OSError:
            return None
        found = re.search(r"^\S+ \S+ ERROR +(.+)$", text, re.MULTILINE)
        return found.group(1).strip() if found else None

    def turn_off(self, patience=30):
        """Let it close what it has open. If it won't, end it."""
        answer = self.ask("POST", "/off", patience)
        if answer is None:
            return
        if answer[0] != 200 or not self._is_gone(10):
            self.tasks("/end", "/tn", TASK)
            if not self._is_gone(10):
                raise SwitchError("flickCast is still running. It was probably started by hand: close that window.")

    def _is_gone(self, seconds):
        until = time.monotonic() + seconds
        while self.look() == ON:
            if time.monotonic() > until:
                return False
            time.sleep(0.2)
        return True
