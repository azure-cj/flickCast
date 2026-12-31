# flickCast

Flick your Android phone, and your Windows laptop shows a ring with every open window and the phone itself. Flick left or right to turn it, and forward to open what is in front, fullscreen.

An app on the phone notices the flick and tells the laptop. The laptop draws the ring, and shows the phone's screen with [scrcpy](https://github.com/Genymobile/scrcpy) over Wi-Fi. It can also use a TV on the laptop's HDMI port.

```
phone                            laptop
flickCast app  -- "toggle" -->   listener.py  -- opens  -->   the ring, or what is in front of it
               -- "next"   -->   listener.py  -- turns  -->   the ring
               <-- picture and sound of the phone over wireless adb --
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

This starts the listener now and at every login, without a window. With `-ByHand` it doesn't start at login. It also adds a firewall rule that lets only the phone in, which is why Windows asks for permission, and puts **flickCast** on the desktop and in the Start menu. Undo everything with `-Remove`.

The app's **Connection** page then tests everything without showing the phone. Tap **Start** to open the ring. Then try a flick: hold the phone upright, facing you, and tip its top edge sharply away from you.

### Updating

Update both sides together. Install the new app over the old one, and on the laptop run `git pull` and then `install.ps1` as above, which also restarts the listener.

## Turning it on and off

Open **flickCast** on the laptop's desktop. The large switch turns flickCast on and off, and closing the window leaves it as it is. Turning it off also closes the ring and the phone's screen.

Below the switch are the phone with its battery, other phones and tablets that adb sees, and the screens, with the one that flickCast uses. **Check** tries everything that a flick needs without showing anything, and says what is wrong.

At the bottom you choose the look of this window and of the ring: the same as Windows, light or dark. A look that you choose while the ring is open shows the next time you flick back to it.

If flickCast was installed before it had this window, `install.ps1 -Shortcuts` adds it to the desktop and the Start menu and changes nothing else.

## The ring

| Flick | In the ring | While something fills the screen |
| --- | --- | --- |
| Forward | Opens the card in front | Goes back to the ring |
| Left | Turns to the next card | Skips 10 seconds in a film, or goes to the next song |
| Right | Turns to the previous card | Goes back 10 seconds, or to the start of the song |

The first card is the phone, then come the open windows, the last used one first. **Close** is the last card, one flick to the right of the phone. It ends the ring and leaves your windows as they were.

For a flick to the side, tip the top edge left or right, or turn your forearm so that the screen faces that way, and let the hand come back at once. Turning the phone and leaving it there doesn't count, so you can still watch videos sideways. The app has buttons for all three flicks.

On the laptop itself, the arrow keys, Enter and Escape do the same, and so does a click on a card. Next to the cards the ring shows the time, both batteries, the Wi-Fi and what is playing. The long opening plays when the ring hasn't been open for half an hour. A flick skips it.

A browser counts as one window, whatever tabs it has. The ring itself is drawn by Microsoft Edge, which waits out of sight so that the ring opens at once. The page it shows loads nothing from the internet. Its lettering, [Saira](https://github.com/google/fonts/tree/main/ofl/saira), which the app uses too, comes with flickCast under the [SIL Open Font License](laptop/page/OFL.txt).

### Films and songs

While one of the laptop's windows fills the screen, flicks to the side go to whatever Windows says is playing, also if that is music behind the window. A shape slides in and says what happened. The seconds of several flicks add up.

- It is a song if there are others before and after it and it is shorter than 10 minutes. Flick right twice for the song before. Everything else is a film, and so is a video on YouTube while it is the one on the screen, because a list there can hold anything.
- A paused film skips too, as long as it is in the window on the screen.
- A live stream or an advert often can't be skipped, and some players don't tell Windows what they play. Then the shape says **Nothing to skip**.
- Netflix stops with an error if another program skips in it, so there flickCast presses the arrow keys instead.

The first time, a line at the top of the screen says what the flicks do. While the phone's own screen is showing, flicks to the side do nothing. The app on the phone says **Choose on the laptop** as long as a window is open, as it does for the ring.

### What a flick opens

In the app, tap **Adjust**, then **Change** next to **What a flick opens**:

- **Choose first** opens the ring. Under **Also show** you can leave out the laptop's windows, so that only the phone and Close are in it, or the time, the batteries, the Wi-Fi and what is playing next to them. A ring that is already open stays as it is.
- **This phone** shows the phone right away, without a ring.

`flick_opens = phone` in `config.ini` also turns the ring off, whatever the app says.

Without the ring, a flick forward shows the phone, and the next one stops it. In between, flicks to the left and right go through Windows' Alt+Tab list, and the highlighted window opens 1.5 seconds after the last one. `pick_after_seconds` changes that pause. Windows doesn't let other programs press keys while one that runs as administrator is in front, or while the laptop is locked.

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

The laptop's settings are in `config.ini`, and [`config.example`](config.example) explains each line. After changing them, turn flickCast off and on again. After changing the token, the port or an address, run `pair` and `install.ps1` again.

## When something goes wrong

Tap **Connection** in the app. It tests the Wi-Fi, the laptop, and whether the laptop can show the phone, says what is wrong, and has the steps for setting it up again.

On the laptop, open **flickCast** and press **Check**. In a terminal, this tests the screen, scrcpy and the connection to the phone, but not whether the listener is running:

```powershell
python laptop\listener.py check
```

When a flick fails, the phone shows why, and its notification has the full text. The laptop's logs are `logs/listener.log`, `logs/scrcpy.log` and `logs/app.log`, and `python laptop\listener.py phone-log` shows the app's. With `--movement` it shows the last two minutes of motion instead, to find out why a flick was missed.

| Problem | What to do |
| --- | --- |
| "Wireless adb is off on the phone" | The phone restarted, which turns it off. Plug it into the laptop by USB and flick again. |
| The same message after every screen lock | Some phones close adb when locked. In Developer options, set **Default USB configuration** to **No data transfer**. If that doesn't help, pair **Wireless debugging** as below, and turn it on when needed. |
| "No answer from the laptop" | Wake the laptop and check that it is on the same Wi-Fi. If it is, open **flickCast** on the laptop and turn it on, or off and on again. |
| "Waiting for Wi-Fi" while you are on it | The router or its addresses changed. Plug the phone in, then run `pair` and `install.ps1` again. |
| "This phone's address changed" | Turn the phone's Wi-Fi off and on, which can bring the old address back. If it doesn't, plug the phone in, then run `pair` and `install.ps1` again. To stop this happening, reserve the address in the router. |
| Flicks only work while the app is open, or stop after a while | The phone froze or closed the app. Do everything under **Finish setting up** in the app. On Infinix, Tecno and itel phones that includes the button on the home screen, and the auto-start list in **Phone Master**. If the phone closes the app anyway, it comes back within minutes of using the phone. |
| flickCast isn't in the list of recent apps | That is on purpose, because swiping it away there would stop flicks. To stop them yourself, turn them off in the app. |
| A flick shows the phone right away, without the ring | Look at **What a flick opens** in the app, under **Adjust**. If it says **Choose first**, either `config.ini` has `flick_opens = phone`, or Edge is missing or didn't start, and then `logs/listener.log` says why. |
| A card shows only an icon | That window is minimised, or didn't answer in time. It opens as usual. |
| "The TV is not connected" | This appears with `screen = tv`. Turn the TV on, pick the right HDMI input, and set Win+P to Extend. |
| The sound comes from the laptop, not the TV | Choose the TV as the output device in Windows sound settings. |
| The picture stutters | In `scrcpy_args`, lower `--video-bit-rate` to `4M` or `--max-size` to `1280`. |
| The picture froze | The Wi-Fi dropped. The mirror closes by itself after about 10 seconds. |
| Black picture after unlocking | A known problem on some phones. Flick to go back to the ring, wait about 5 seconds, then open the phone again. |
| Nothing works with the laptop closed | Closing the lid puts it to sleep. Change that in Windows power settings. |

**Recovering without a cable.** Turn on **Wireless debugging** in Developer options, choose **Pair device with pairing code**, and run `adb pair` on the laptop with the address and code it shows. After a restart, turning on Wireless debugging is then enough.

**After a week without use.** The phone forgets a laptop it hasn't seen for 7 days. Plug it in and run `pair` again, or turn on **Disable adb authorization timeout** in Developer options.

## Testing by hand

Turn flickCast off, then start a listener that only answers this laptop:

```powershell
python laptop\listener.py serve --local-test
```

In another window, with the token from `config.ini`:

```powershell
curl.exe -X POST -H "Authorization: Bearer YOUR_TOKEN" "http://127.0.0.1:8765/toggle"
```

Afterwards, press Ctrl+C in the first window and turn flickCast on again.

`/start`, `/stop`, `/next`, `/previous`, `GET /status` and `GET /check` work the same way. After `/toggle` or `/start`, `?opens=phone` leaves out the ring, and `?windows=no&facts=no` shows less in it. `python tests\run_all.py` runs the automated tests. They need Windows, but no phone or TV. GitHub builds and tests the app on every push.

## Security

- The listener answers only the phone's IP address, and only with the right token. The firewall rule blocks everyone else before that. With the token, the laptop itself may ask how it is and turn it off, which the phone can't.
- The app works only on the Wi-Fi where the laptop is, and sends the token only after the laptop has proved that it knows it.
- The token travels over plain HTTP, so your Wi-Fi password is what keeps it private. All it can do is open and close the ring and the mirror, and switch windows.
- The pages of the ring and of the laptop's app are served only inside the laptop, at addresses that change with every start. Pictures of your windows stay in memory and are dropped when the ring closes.
- The app asks for no access to your location, files or screen. Its settings can only be changed in the app and over adb.
- Wireless adb is the bigger door. While it is on, anyone on your Wi-Fi can ask to connect, and the phone shows a prompt. Never approve one you didn't expect. Restarting the phone turns it off.
- `config.ini` holds the token and is never committed.
