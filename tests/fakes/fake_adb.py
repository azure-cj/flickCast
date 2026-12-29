"""Stands in for adb. The phone's state lives in the JSON file named by FAKE_PHONE."""

import json
import os
import sys
import time

path = os.environ["FAKE_PHONE"]
with open(path) as f:
    phone = json.load(f)
args = sys.argv[1:]
serial = None
if time.time() > phone.get("asked_at", float("inf")) + phone.get("allowed_after", float("inf")):  # the user taps Allow
    phone["authorized"] = phone["connected"] = True
    del phone["asked_at"]
if args[0] == "-s":
    serial, args = args[1], args[2:]


def finish(text, code=0):
    with open(path, "w") as f:
        json.dump(phone, f)
    print(text)
    sys.exit(code)


command = args[0]
if serial == "FAKEUSB123" and phone["listening"] and phone.get("usb_after_restart"):
    finish(phone["usb_after_restart"], 1)
if command == "start-server":
    finish("")
if command == "kill-server":
    phone["killed"] = True
    finish("")
if command == "devices":
    rows = ["List of devices attached"]
    if phone["usb"]:
        rows.append(f"FAKEUSB123\t{phone['usb']}")
    if phone["tls"]:
        rows.append("adb-FAKEUSB123-aBcDeF._adb-tls-connect._tcp\tdevice")
    if phone["connected"]:
        rows.append(f"{phone['serial']}\tdevice")
    if phone.get("other"):
        rows.append(f"OTHER456\t{phone['other']} product:x model:Tab_S9 device:y transport_id:3")
    finish("\n".join(rows))
if command == "disconnect":
    phone["connected"] = False
    finish("disconnected")
if command == "tcpip":
    if "FAKEUSB123" not in str(serial):
        finish(f"error: device '{serial}' not found", 1)
    phone["listening"] = True
    finish("restarting in TCP mode port: 5555")
if command == "connect":
    if not phone["listening"]:
        time.sleep(30)
    if not phone["authorized"]:
        # The real adb also exits 0 here.
        phone.setdefault("asked_at", time.time())
        finish(f"failed to authenticate to {args[1]}")
    phone["connected"] = True
    finish(f"connected to {args[1]}")
if serial and "FAKEUSB123" not in serial and not phone["connected"]:
    finish(f"error: device '{serial}' not found", 1)
if command == "get-state":
    finish("device")
if command == "shell" and args[1:3] == ["pm", "path"]:
    finish(f"package:/data/app/{args[3]}/base.apk" if phone["app"] else "", 0 if phone["app"] else 1)
if command == "shell" and args[1] == "am":
    phone["opened"] = args[-1]
    finish("Starting: Intent")
if command == "shell" and args[1:3] == ["content", "write"]:
    phone["written"] = sys.stdin.read()
    finish("")
if command == "shell" and args[1:3] == ["content", "read"]:
    # The real command also exits 0 after an error.
    finish(phone["status"] or "Error while accessing provider:setup")
if command == "shell" and args[1].startswith("ip "):
    finish("    inet 192.0.2.50/24 brd 192.0.2.255 scope global wlan0")
if command == "shell" and "pidof" in args[1]:  # everything that the laptop's app shows
    finish(f"  mWakefulness={phone['wake']}\n  level: 61\napp={'4711' if phone['app'] else ''}\nname=Test phone\nmodel=X1")
if command == "shell":
    finish(f"  mWakefulness={phone['wake']}")
finish(f"fake adb: unknown command {args}", 1)
