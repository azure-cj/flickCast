"""Whether flickCast is light or dark on the laptop. That is chosen in its app, and the ring follows."""

import winreg
from pathlib import Path

from settings import DEFAULT_CONFIG

LOOKS = ("windows", "light", "dark")  # the first one: as light or dark as Windows
_THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def look_file(config=DEFAULT_CONFIG):
    """Not config.ini, which holds the token: with every change there, the app reads everything again."""
    return Path(config).with_name("look.txt")


def read_look(file):
    try:
        look = file.read_text("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        look = ""
    return look if look in LOOKS else LOOKS[0]


def is_light(look):
    if look != LOOKS[0]:
        return look == "light"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME) as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] != 0
    except OSError:
        return True
