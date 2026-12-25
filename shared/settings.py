"""Reading and editing config.ini. Used on both the laptop and the phone."""

import configparser
import ipaddress
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.ini"
EXAMPLE_CONFIG = ROOT / "config.example"
PLACEHOLDER_TOKEN = "CHANGE_ME"


class ConfigError(Exception):
    """config.ini is missing something. The message says what to do about it."""


def read_config(path, how_to_create):
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"{path} does not exist. {how_to_create}")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8-sig")
    except (configparser.Error, UnicodeDecodeError) as err:
        raise ConfigError(f"{path} is not valid: {err}") from err
    for section in ("shared", "laptop", "phone", "flick"):
        if not parser.has_section(section):
            raise ConfigError(f"{path} has no [{section}] section. Compare it with config.example.")
    return parser


def require_token(parser):
    token = parser.get("shared", "token", fallback="").strip()
    if token == PLACEHOLDER_TOKEN or len(token) < 16 or not token.isascii():
        raise ConfigError("Set token in config.ini to a random value of 16 or more plain characters.")
    return token


def require_ip(parser, key):
    text = parser.get("shared", key, fallback="").strip()
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        raise ConfigError(f"{key} in config.ini is not an IP address: '{text}'") from None


def number(parser, section, key, default):
    text = parser.get(section, key, fallback="").strip()
    try:
        return float(text) if text else default
    except ValueError:
        raise ConfigError(f"{key} in config.ini is not a number: '{text}'") from None


def set_config_value(path, key, value):
    """Change one value and keep every comment in the file."""
    text = Path(path).read_text("utf-8-sig")
    text, count = re.subn(
        rf"^{re.escape(key)}[ \t]*=.*$", lambda _: f"{key} = {value}", text, count=1, flags=re.MULTILINE
    )
    if not count:
        raise ConfigError(f"{path} has no '{key} =' line to update.")
    Path(path).write_text(text, "utf-8", newline="\n")
