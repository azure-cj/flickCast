"""Start and stop the one scrcpy window that belongs to flickCast."""

import ctypes
import logging
import os
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

from desktop import activate, bring_to_front, wait_until

log = logging.getLogger("flickcast.player")

WINDOW_TITLE = "flickCast mirror"
WM_CLOSE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
SYNCHRONIZE = 0x00100000
NO_WINDOW = subprocess.CREATE_NO_WINDOW
# Programs started at login can run below normal priority, and pass that on.
NORMAL_PRIORITY = subprocess.NORMAL_PRIORITY_CLASS

EXIT_REASONS = {
    1: "scrcpy could not start",
    2: "the phone disconnected",
}

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_enum_proc, wintypes.LPARAM]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]


class PlayerError(Exception):
    """scrcpy did not start. The message says why."""


def _process_image(pid):
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        _kernel32.CloseHandle(handle)


def _close_window(hwnd, pid):
    """Close a window and wait for its process to end. Returns False if it won't."""
    handle = _kernel32.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, pid)
    if not handle:
        return not _process_image(pid)
    try:
        _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        if _kernel32.WaitForSingleObject(handle, 2000) == 0:
            return True
        log.warning("scrcpy ignored the close request, ending it")
        _kernel32.TerminateProcess(handle, 1)
        return _kernel32.WaitForSingleObject(handle, 2000) == 0
    finally:
        _kernel32.CloseHandle(handle)


class Player:
    def __init__(self, command, extra_args=(), adb_path=None, log_path="scrcpy.log",
                 title=WINDOW_TITLE):
        self.command = list(command)
        self.extra_args = list(extra_args)
        self.adb_path = adb_path
        self.log_path = Path(log_path)
        self.title = title
        self._proc = None

    def _window(self):
        """(hwnd, pid) of our window, or None.

        Title and program must both match, so a folder or browser tab with the
        same title is never touched. Looking at windows rather than only at our
        own child process also finds a mirror left over from a listener restart.
        """
        program = os.path.basename(self.command[0]).lower()
        found = []

        def visit(hwnd, _data):
            if _user32.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(256)
                _user32.GetWindowTextW(hwnd, title, 256)
                if title.value == self.title:
                    pid = wintypes.DWORD()
                    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if os.path.basename(_process_image(pid.value)).lower() == program:
                        found.append((hwnd, pid.value))
            return True

        _user32.EnumWindows(_enum_proc(visit), 0)
        return found[0] if found else None

    @property
    def hwnd(self):
        window = self._window()
        return window[0] if window else None

    def is_running(self):
        if self._proc is not None and self._proc.poll() is None:
            return True
        return self._window() is not None

    def window_rect(self):
        window = self._window()
        rect = wintypes.RECT()
        if not window or not _user32.GetWindowRect(window[0], ctypes.byref(rect)):
            return None
        return rect.left, rect.top, rect.right, rect.bottom

    def start(self, serial, screen, timeout=12, covered=False, background=None):
        """Open the mirror fullscreen on a monitor. Returns once its window is showing.
        covered: something in front hides it for now, and should stay there.
        background: the colour around the phone's screen, instead of the one in scrcpy_args."""
        args = self.command + [
            f"--serial={serial}",
            f"--window-title={self.title}",
            "--fullscreen",
            # A window at a monitor's exact corner goes fullscreen on that monitor.
            f"--window-x={screen.x}",
            f"--window-y={screen.y}",
        ]
        # On a TV nothing should cover the mirror. On the laptop, Alt+Tab has to.
        if not screen.internal:
            args.append("--always-on-top")
        args += self.extra_args
        if background:
            args.append(f"--background-color={background}")  # the last one counts

        env = os.environ.copy()
        if self.adb_path:
            env["ADB"] = str(self.adb_path)

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "wb") as out:
            proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                env=env, creationflags=NO_WINDOW | NORMAL_PRIORITY,
            )
        self._proc = proc

        wait_until(lambda: proc.poll() is not None or self._window(), timeout)
        if proc.poll() is not None:
            reason = EXIT_REASONS.get(proc.returncode, f"scrcpy exited with code {proc.returncode}")
            detail = self._first_error()
            raise PlayerError(f"{reason[0].upper()}{reason[1:]}{': ' + detail if detail else '.'}")
        if not self._window():
            proc.kill()
            proc.wait()
            raise PlayerError(f"scrcpy opened no window within {timeout:g} seconds.")
        if screen.internal:
            (activate if covered else bring_to_front)(self._window()[0])

        threading.Thread(target=self._report_exit, args=(proc,), daemon=True).start()

    def focus(self):
        """Put the mirror in front again, after something else has covered it."""
        window = self._window()
        if window:
            bring_to_front(window[0])

    def stop(self):
        """Close the mirror. Asks politely first so scrcpy restores phone settings."""
        proc, self._proc = self._proc, None
        window = self._window()
        if window and not _close_window(*window):
            raise PlayerError("scrcpy could not be stopped.")
        if proc is not None:
            try:
                proc.wait(0.5)
            except subprocess.TimeoutExpired:  # it never got as far as a window
                proc.kill()
                proc.wait()

    def _first_error(self):
        try:
            lines = self.log_path.read_text("utf-8", "replace").splitlines()
        except OSError:
            return ""
        errors = [line.split("ERROR:", 1)[1].strip() for line in lines if "ERROR:" in line]
        return errors[0] if errors else ""  # later ones only say that it gave up

    def _report_exit(self, proc):
        code = proc.wait()
        if self._proc is not proc:
            return  # stop() ended it
        if code == 0:
            log.info("Mirror closed on the laptop")
        else:
            log.warning("Mirror ended: %s", EXIT_REASONS.get(code, f"exit code {code}"))
