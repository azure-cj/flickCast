# flickCast

Flick your Android phone and its screen appears fullscreen on your Windows laptop. Flick again to stop. While it shows, a flick to the left or right moves through the laptop's open windows, like Alt+Tab.

An app on the phone notices the flick and tells the laptop, and the laptop opens [scrcpy](https://github.com/Genymobile/scrcpy) over Wi-Fi. It can also use a TV on the laptop's HDMI port.

```
phone                            laptop
flickCast app  -- "toggle" -->   listener.py  -- starts scrcpy -->   phone's screen, fullscreen
               -- "next"   -->   listener.py  -- presses keys  -->   Windows' Alt+Tab list
               <-- picture and sound over wireless adb --
```

## What you need

- Windows 10 or 11, with Git (`winget install --exact Git.Git`) and Python 3.12 or newer from python.org. If the Python installer offers "Add python.exe to PATH", tick it. Open a new PowerShell window afterwards.
- Optional: a TV on HDMI, with Windows set to **Extend** (Win+P)
- An Android 13 or newer phone with a gyroscope, on the same Wi-Fi as the laptop
- A USB cable for the setup

## Setup

### 1. Laptop

```powershell
winget install --exact Genymobile.scrcpy
git clone https://github.com/azure-cj/flickCast
cd flickCast
python laptop\listener.py init
python laptop\listener.py displays
```

`init` creates `config.ini` with a random token. The phone's screen opens on the laptop's own screen. To use a TV instead, set `screen = tv` in `config.ini`. `displays` lists the monitors and shows which one is used.

In your router, reserve the current addresses of the laptop and the phone so they never change.

### 2. Phone

1. Download `flickCast.apk` from the [latest release](https://github.com/azure-cj/flickCast/releases/latest) on the phone and open it. Android asks once whether your browser may install apps.
2. Open **Settings > About phone** and tap **Build number** seven times. On some phones it is one level deeper, under the version or software information.
3. Open **Developer options** and turn on **USB debugging**.

### 3. Pair them, once, over USB

Connect the phone to your home Wi-Fi, plug it into the laptop, unlock it, and run:

```powershell
python laptop\listener.py pair
```

If the phone asks what to use USB for, choose **File transfer**.

On the phone, tick **Always allow from this computer** first, then tap **Allow**. If it asks a second time, do the same again.

`pair` turns on wireless adb, saves the phone's address, and gives the app the laptop's address and the token. The app then opens on the phone. Allow what it asks for, or Android will close it after a while. On Infinix, Tecno and itel phones it also asks to put a button on the home screen. Keep it there: these phones freeze an app a few seconds after it leaves the screen, unless it has a widget.

Before pairing, the app shows these steps too.

### 4. Start the listener

```powershell
powershell -ExecutionPolicy Bypass -File laptop\install.ps1
```

This starts the listener now and at every login, without a window. It also adds a firewall rule that lets only the phone in, which is why Windows asks for permission. Undo both with `-Remove`.

The app's **Connection** page then tests everything without showing the phone. Tap **Start** to try the whole chain, and **Stop** to end it. Then try a flick: hold the phone upright, facing you, and tip its top edge sharply away from you.

## Switching windows

While the phone is showing on the laptop:

| Flick | What happens |
| --- | --- |
| Left | Opens the list of windows and goes to the next one |
| Right | Goes to the previous one |
| Stop flicking | After 1.5 seconds the highlighted window opens |
| Forward | Stops showing the phone |

For a flick to the side, tip the top edge left or right, or turn your forearm so that the screen faces that way, and let the hand come back at once. Turning the phone and leaving it there doesn't count, so you can still watch videos sideways. The app also has buttons for the next and previous window.

The phone is one of the windows in the list, so you can flick back to it. `pick_after_seconds` in `config.ini` changes the pause. Windows doesn't let other programs press keys while one that runs as administrator is in front, or while the laptop is locked.

## Tuning

Your grip and your phone decide what a flick looks like. If forward flicks are missed, or everyday movement starts the mirror, tap **Adjust** in the app. Move the slider, or let the app learn:

1. Record **10 forward flicks**. Flick once each time the phone buzzes. Flick the way you really will: hard practice flicks lead to settings that are too strict.
2. Record **Everyday movement**. Handle the phone as usual for a minute, without flicking.
3. The app compares its current settings with better ones and lets you choose. It uses all recordings, and leaves out missed cues and flicks much weaker than the rest.

**Recent movements** on the same page says why a movement did or didn't count:

| It says | On real flicks, this helps |
| --- | --- |
| too gentle | Move the slider toward Lighter. |
| wrong direction, too slow, turned N degrees, no jolt | Record 10 forward flicks. |
| already moving before it | Hold the phone still for a moment first. |
| swinging back from the other way | Pull the phone back more gently before the flick, and don't flick while you are still raising it. |
| put down on something | Let the phone swing back a little instead of stopping dead. |
| to the side: too gentle, too slow | Flick to the side faster. It should take about a fifth of a second. |
| to the side: turned N degrees, wrong direction | Turn the phone a little further, and only to the side. |
| to the side: turned and stayed there | Bring the phone back right after the flick. |

## Settings

The laptop's settings are in `config.ini`, and [`config.example`](config.example) explains each line. After changing them, run `install.ps1` again. After changing the token or an address, run `pair` first.

## When something goes wrong

Tap **Connection** in the app. It tests the Wi-Fi, the laptop, and whether the laptop can show the phone, says what is wrong, and has the steps for setting it up again.

On the laptop, this tests the screen, scrcpy and the connection to the phone, but not whether the listener is running:

```powershell
python laptop\listener.py check
```

When a flick fails, the phone shows why, and its notification has the full text. The laptop's logs are `logs/listener.log` and `logs/scrcpy.log`, and `python laptop\listener.py phone-log` shows the app's. With `--movement` it shows the last two minutes of motion instead, to find out why a flick was missed.

| Problem | What to do |
| --- | --- |
| "Wireless adb is off on the phone" | The phone restarted, which turns it off. Plug it into the laptop by USB and flick again. |
| The same message after every screen lock | Some phones close adb when locked. In Developer options, set **Default USB configuration** to **No data transfer**. If that doesn't help, pair **Wireless debugging** as below, and turn it on when needed. |
| "No answer from the laptop" | Wake the laptop and check that it is on the same Wi-Fi. If it is, run `install.ps1` again to restart the listener. |
| "Waiting for Wi-Fi" while you are on it | The router or its addresses changed. Plug the phone in, then run `pair` and `install.ps1` again. |
| "This phone's address changed" | Turn the phone's Wi-Fi off and on, which can bring the old address back. If it doesn't, plug the phone in, then run `pair` and `install.ps1` again. To stop this happening, reserve the address in the router. |
| Flicks only work while the app is open, or stop after a while | The phone froze or closed the app. Do everything under **Finish setting up** in the app. On Infinix, Tecno and itel phones that includes the button on the home screen, and the auto-start list in **Phone Master**. If the phone closes the app anyway, it comes back within minutes of using the phone. |
| flickCast isn't in the list of recent apps | That is on purpose, because swiping it away there would stop flicks. To stop them yourself, turn them off in the app. |
| "The TV is not connected" | This appears with `screen = tv`. Turn the TV on, pick the right HDMI input, and set Win+P to Extend. |
| The sound comes from the laptop, not the TV | Choose the TV as the output device in Windows sound settings. |
| The picture stutters | In `scrcpy_args`, lower `--video-bit-rate` to `4M` or `--max-size` to `1280`. |
| The picture froze | The Wi-Fi dropped. The mirror closes by itself after about 10 seconds. |
| Black picture after unlocking | A known problem on some phones. Flick to stop the mirror, wait about 5 seconds, then flick again. |
| Nothing works with the laptop closed | Closing the lid puts it to sleep. Change that in Windows power settings. |

**Recovering without a cable.** Turn on **Wireless debugging** in Developer options, choose **Pair device with pairing code**, and run `adb pair` on the laptop with the address and code it shows. After a restart, turning on Wireless debugging is then enough.

**After a week without use.** The phone forgets a laptop it hasn't seen for 7 days. Plug it in and run `pair` again, or turn on **Disable adb authorization timeout** in Developer options.

## Testing by hand

Stop the installed listener, then start one that only answers this laptop:

```powershell
Stop-ScheduledTask flickCast
python laptop\listener.py serve --local-test
```

In another window, with the token from `config.ini`:

```powershell
curl.exe -X POST -H "Authorization: Bearer YOUR_TOKEN" http://127.0.0.1:8765/toggle
```

Afterwards, press Ctrl+C in the first window and run `Start-ScheduledTask flickCast`.

`/start`, `/stop`, `/next`, `/previous`, `GET /status` and `GET /check` work the same way. `python tests\run_all.py` runs the automated tests. They need Windows, but no phone or TV. GitHub builds and tests the app on every push.

## Security

- The listener answers only the phone's IP address, and only with the right token. The firewall rule blocks everyone else before that.
- The app works only on the Wi-Fi where the laptop is, and sends the token only after the laptop has proved that it knows it.
- The token travels over plain HTTP, so your Wi-Fi password is what keeps it private. All it can do is start and stop the mirror and switch windows.
- The app asks for no access to your location, files or screen. Its settings can only be changed in the app and over adb.
- Wireless adb is the bigger door. While it is on, anyone on your Wi-Fi can ask to connect, and the phone shows a prompt. Never approve one you didn't expect. Restarting the phone turns it off.
- `config.ini` holds the token and is never committed.
