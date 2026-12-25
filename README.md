# flickCast

Flick your Android phone toward the TV and its screen appears fullscreen on the TV. Flick again to stop.

The TV is only a second monitor for a Windows laptop. The phone notices the flick and tells the laptop, and the laptop opens [scrcpy](https://github.com/Genymobile/scrcpy) on the TV over Wi-Fi.

```
phone (Termux)                      laptop (Windows)                TV (HDMI)
flick.py  -- "toggle" over HTTP -->  listener.py  -- starts scrcpy -->  phone screen
          <-- picture and sound over wireless adb --
```

It has been tested with simulated motion and stand-ins for the phone and scrcpy. The thresholds in `config.example` are starting points, so record your own flicks before relying on them ([Tuning](#tuning)).

## What you need

- Windows 10 or 11, with Git (`winget install --exact Git.Git`) and Python 3.12 or newer from python.org. If the Python installer offers "Add python.exe to PATH", tick it. Open a new PowerShell window afterwards.
- A TV on HDMI, with Windows set to **Extend** (Win+P)
- An Android 12 or newer phone with a gyroscope, on the same Wi-Fi as the laptop
- A USB cable for the first setup

## Setup

### 1. Laptop

```powershell
winget install --exact Genymobile.scrcpy
git clone https://github.com/azure-cj/flickCast
cd flickCast
python laptop\listener.py init
python laptop\listener.py displays
```

`init` creates `config.ini` with a random token. `displays` shows which monitor it takes for the TV. If it picks the wrong one, set `tv_display` in `config.ini`.

In your router, reserve the current addresses of the laptop and the phone so they never change.

### 2. Pair the phone, once, over USB

1. On the phone, open **Settings > About phone** and tap **Build number** seven times. On some phones it is one level deeper, under the version or software information.
2. Open **Developer options** and turn on **USB debugging**.
3. Connect the phone to your home Wi-Fi and plug it into the laptop.
4. Run this. On the phone, tick **Always allow from this computer** first, then tap **Allow**. If it asks a second time, do the same again:

```powershell
python laptop\listener.py pair
```

This turns on wireless adb, saves the phone's address, and copies `config.ini` to the phone's Download folder.

### 3. Start the listener

```powershell
powershell -ExecutionPolicy Bypass -File laptop\install.ps1
```

This starts the listener now and at every login, without a window. It also adds a firewall rule that lets only the phone in, which is why Windows asks for permission. Undo both with `-Remove`.

### 4. Phone

1. Install **Termux**, **Termux:API** and **Termux:Boot**, all three from [F-Droid](https://f-droid.org/packages/com.termux/). Copies from different stores don't work together, and the Google Play version lacks the sensor commands.
2. Turn **Location** on, and set the Termux:API app's location permission to **Allow all the time**. Android hides the Wi-Fi name otherwise.
3. In Termux:

```sh
termux-setup-storage
pkg update && pkg install python git termux-api
git clone https://github.com/azure-cj/flickCast ~/flickCast
cd ~/flickCast/phone
python flick.py setup
```

`setup` takes in the config, remembers the Wi-Fi you are on as home, finds the sensors, and tests every part. Then try the whole chain without a flick:

```sh
python flick.py send
```

### 5. Keep it running

1. Open Termux:Boot once.
2. In Termux:

```sh
mkdir -p ~/.termux/boot
cp ~/flickCast/phone/boot.sh ~/.termux/boot/flickcast.sh
nohup sh ~/.termux/boot/flickcast.sh >/dev/null 2>&1 &
```

3. Stop Android from closing it:
   - Set battery use to **Unrestricted** for all three Termux apps.
   - Allow all three to auto-start. On Infinix and Tecno this is usually under **Phone Master > Auto-start management**.
   - Lock Termux in the recent apps list.
   - In Developer options, turn on **Disable child process restrictions**.

The wake lock uses some battery. The sensors are only on while the screen is on and you are at home.

## Tuning

Your grip and your phone decide what a flick looks like, so record a few. If flickCast is running, stop it first with `pkill -f flick.py`.

```sh
cd ~/flickCast/phone
python flick.py log flick      # 10 flicks, one each time it says NOW
python flick.py log other      # a minute of pocketing, putting down, walking
python flick.py suggest        # compares them and prints settings
python flick.py suggest --save # the same, and puts them in config.ini
```

Hold the phone upright, facing you, and tip its top edge sharply toward the TV. Flick the way you really will: hard practice flicks lead to a threshold that is too strict.

`suggest` says how many of your flicks the old and new settings catch, and how often ordinary handling sets them off. It leaves out missed cues and flicks much weaker than the rest. More recordings make it more reliable, and it uses all of them. Delete files from `recordings/` to start over.

To see why a movement did or didn't count, watch it live:

```sh
python flick.py run --verbose
```

| It says | Change in `[flick]` |
| --- | --- |
| `too gentle` on real flicks | lower `peak_rotation` |
| `too slow` on real flicks | raise `max_duration_ms` |
| `turned N degrees` on real flicks | widen `min_angle` or `max_angle` |
| `wrong direction` on real flicks | record flicks and use `suggest`, which finds the right `axis` |
| `no jolt` on real flicks | lower `min_jolt` |
| `already moving before it` on real flicks | raise `calm_rotation` |
| `put down on something` on real flicks | let the phone swing back a little instead of stopping dead |
| ordinary handling counts as a flick | raise `peak_rotation` by 1, then `min_jolt` |

After changing settings, start flickCast again:

```sh
pkill -f flick.py
nohup sh ~/.termux/boot/flickcast.sh >/dev/null 2>&1 &
```

## Settings

Everything is in `config.ini`, and [`config.example`](config.example) explains each line. The phone and the laptop each have their own copy, and `token`, `laptop_ip`, `phone_ip` and `port` must match. After changing the laptop's copy, run `install.ps1` again.

## When something goes wrong

Two commands test each part and say what to fix:

```powershell
python laptop\listener.py check
```

```sh
python flick.py check
```

Failures also show up on the phone as a message. The logs are `logs/listener.log` and `logs/scrcpy.log` on the laptop, and `logs/flick.log` on the phone.

| Problem | What to do |
| --- | --- |
| "Wireless adb is off on the phone" | The phone restarted, which turns it off. Plug it into the laptop by USB and flick again. |
| "This phone's IP is now ..." | Plug the phone in and run `pair`, then `install.ps1` on the laptop and `python flick.py setup` on the phone. Start flickCast on the phone again. To stop this happening, reserve the address in the router. |
| The same message after every screen lock | Some phones close adb when locked. Pair **Wireless debugging** as below, and turn it on when needed. |
| "The TV is not connected" | Turn the TV on, pick the right HDMI input, and set Win+P to Extend. |
| The sound comes from the laptop | Choose the TV as the output device in Windows sound settings. |
| The picture stutters | In `scrcpy_args`, lower `--video-bit-rate` to `4M` or `--max-size` to `1280`. |
| The picture froze | The Wi-Fi dropped. The mirror closes by itself after about 10 seconds. |
| Black picture after unlocking | A known problem on some phones. Flick twice to restart the mirror. |
| Flicks stop working after a while | Android froze Termux:API. In Developer options, set **Suspend execution for cached apps** to Disabled. |
| Nothing works with the laptop closed | Closing the lid puts it to sleep. Change that in Windows power settings. |

**Recovering without a cable.** Turn on **Wireless debugging** in Developer options, choose **Pair device with pairing code**, and run `adb pair` on the laptop with the address and code it shows. After a restart, turning on Wireless debugging is then enough.

**After a week without use.** The phone forgets a laptop it hasn't seen for 7 days. Plug it in, run `pair` again, then `python flick.py setup` on the phone. Your tuning is kept.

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

`/start`, `/stop` and `GET /status` work the same way. `python tests\run_all.py` runs the automated tests. They need Windows, but no phone or TV.

## Security

- The listener answers only the phone's IP address, and only with the right token. The firewall rule blocks everyone else before that.
- The token travels over plain HTTP, so your Wi-Fi password is what keeps it private. All it can do is start and stop the mirror.
- Wireless adb is the bigger door. While it is on, anyone on your Wi-Fi can ask to connect, and the phone shows a prompt. Never approve one you didn't expect. Restarting the phone turns it off.
- `config.ini` holds the token and is never committed.
