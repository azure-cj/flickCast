"""What is connected: the paired phone, other phones and tablets, and the screens."""

import re
from dataclasses import asdict, dataclass

import displays
from listener import APP

# One question for everything, because each one takes a moment over Wi-Fi.
ABOUT = (
    "dumpsys power | grep mWakefulness=; dumpsys battery | grep level:; "
    f"echo app=$(pidof {APP}); echo name=$(settings get global device_name); echo model=$(getprop ro.product.model)"
)


@dataclass
class Device:
    kind: str  # phone, screen or other
    name: str
    text: str
    state: str = "off"  # on, off, or problem: it is there, but something has to be done
    battery: int | None = None

    for_page = asdict


@dataclass
class About:
    awake: bool
    battery: int | None
    app_runs: bool
    name: str


def about(adb, serial):
    """What a phone says about itself, or None if it doesn't answer."""
    _, output = adb.run("-s", serial, "shell", ABOUT, timeout=6)

    def find(pattern):
        found = re.search(pattern, output, re.MULTILINE)
        return found.group(1).strip() if found else ""

    wake = find(r"mWakefulness=(\w+)")
    if not wake:
        return None
    level, name = find(r"level: (\d+)"), find(r"^name=(.*)$")
    return About(wake == "Awake", int(level) if level else None, bool(find(r"^app=(.*)$")),
                 name if name not in ("", "null") else find(r"^model=(.*)$"))


def phones(adb, known_name="", may_connect=False):
    """The paired phone first, then whatever else adb sees."""
    links = adb.everything()
    return [_paired(adb, links, known_name, may_connect)] + [
        Device("other", model or serial, "Not paired with flickCast", "on" if state == "device" else "off")
        for serial, (state, model) in links.items() if serial != adb.serial and not adb.is_ours(serial)]


def _paired(adb, links, known_name, may_connect):
    """may_connect: nobody else uses the link now, so it can be opened again."""
    found = about(adb, adb.serial) if links.get(adb.serial, ("",))[0] == "device" else None
    if not found and may_connect and adb.refresh():
        found = about(adb, adb.serial)
    other_links = [(serial, state) for serial, (state, _) in links.items() if adb.is_ours(serial)]
    cable = next((s for s, state in other_links if state == "device"), None)
    if found:
        return _connected(found)
    waiting = adb.waiting_for_approval or any(state == "unauthorized" for state in
                                              [links.get(adb.serial, ("",))[0], *(s for _, s in other_links)])
    if waiting:
        return Device("phone", known_name or "Your phone", "Unlock it, tick Always allow and tap Allow.", "problem")
    if cable:
        found = about(adb, cable)
        return Device("phone", found and found.name or known_name or "Your phone",
                      "Only connected by cable. Press Check to connect it over Wi-Fi.", "problem", found and found.battery)
    return Device("phone", known_name or "Your phone",
                  "Not connected. Unlock it and check that it is on this Wi-Fi.")


def _connected(found):
    if not found.app_runs:
        return Device("phone", found.name, "Connected, but flickCast is closed on it. Open it there.", "problem", found.battery)
    return Device("phone", found.name, f"Connected over Wi-Fi, screen {'on' if found.awake else 'off'}", "on", found.battery)


def screens(shown, wanted):
    """The monitors, and which of them flickCast uses."""
    problem = None
    try:
        used = displays.pick_screen(shown, wanted)
    except displays.DisplayError as err:
        used, problem = None, str(err)
    found = [Device("screen", d.name, ", ".join([*([] if d.internal else [d.connection]), f"{d.width} x {d.height}",
                                                 *(["flickCast opens here"] if d is used else [])]), "on") for d in shown]
    if problem:
        missing = "TV" if wanted.strip().lower() == "tv" else "Laptop screen" if wanted.strip().lower() == "laptop" else wanted
        found.append(Device("screen", missing, problem, "problem"))
    return found
