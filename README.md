# VR-Steer

**Turn your phone into a wireless steering wheel, pedals and paddle shifters for PC racing games.**

Tilt the phone to steer, slide your thumbs on two analog bars for throttle and brake, tap the
paddles to shift. Windows sees an ordinary game controller, so any game that supports a wheel or
gamepad works — Assetto Corsa, ACC, Dirt Rally, anything.

```
   📱 Phone                          💻 PC
┌─────────────┐                 ┌──────────────────┐
│  tilt       │   JSON / UDP    │  WheelBridge     │    vJoy      ┌──────────┐
│  pedals     │ ──────────────► │  (tray app)      │ ──────────►  │   Game   │
│  shifters   │   over WiFi     │                  │   virtual    └──────────┘
└─────────────┘                 └──────────────────┘   controller
       └────── finds the PC by itself (Bonjour/mDNS) ──────┘
```

No cables. No manual IP addresses. The phone finds your PC on its own.

---

## Quick start

You need **two pieces**: the receiver on your PC, and the app on your phone.

### 1. PC — install the receiver

Download **`VRSteer-Setup.exe`** from the
[latest release](https://github.com/WIN-K-Bug/VR-Steer/releases/latest) and run it.

That one file does everything:

- installs the WheelBridge receiver
- installs the **vJoy** virtual-controller driver, but only if you don't already have it
- starts it automatically every time you log in

When it's running you'll see a tray icon. That's it — no terminal, no configuration.

> **Then open vJoyConf** (installed alongside vJoy) and make sure **Device 1** has the
> **X, Y and Z axes** enabled and **8 buttons** (2 is enough for the paddles alone; 8 also unlocks the six centre buttons). This is the one manual step, and only
> needed once.

### 2. Phone — install the app

**Android 7.0+** — download **`VR-Steer.apk`** from the
[latest release](https://github.com/WIN-K-Bug/VR-Steer/releases/latest) and install it.
You'll need to allow "install from unknown sources" the first time.

**iPhone, or any phone with a browser** — nothing to install:

1. Open **WheelBridge** from the Start menu (or click its tray icon). The page that appears shows a
   QR code for the WiFi you're on now, and follows the phone's progress. Scan it with the camera.
2. The first time, the phone's browser warns that the connection is not private, because your PC
   made its own certificate. The page you scanned shows which buttons to tap for that browser.
3. Lock screen rotation (**Portrait Orientation Lock** on iPhone), tap **Start driving** and allow
   motion access. Hold the phone sideways with its top edge on your left.

Changed phone or WiFi? Open WheelBridge again and scan the new code.

If Windows Firewall asks about WheelBridge, allow it on **Private** networks. The number in the
status pill is the round trip to your PC and back.

### 3. Drive

1. Put the **phone and PC on the same WiFi network**.
2. Open the app. It finds your PC automatically — the status pill turns green and says
   *Connected to YOUR-PC*.
3. Hold the phone like a wheel and tap **Center** to set your neutral position.
4. In your game's controller settings, map the axes and buttons (see the table below).

---

## Controls

| On the phone | vJoy output | Map it in-game to |
|---|---|---|
| **Tilt** left / right | X axis | Steering |
| **ACCEL** bar (right side) | Y axis | Throttle |
| **BRAKE** bar (left side) | Z axis | Brake |
| **GEAR UP** paddle (top right) | Button 1 | Shift up |
| **GEAR DN** paddle (top left) | Button 2 | Shift down |
| **HANDBRAKE** (centre grid) | Button 3 | Handbrake — or anything |
| **PIT LIMIT** | Button 4 | Pit limiter — or anything |
| **DRS** | Button 5 | DRS — or anything |
| **KERS** | Button 6 | KERS / boost — or anything |
| **LIGHTS** | Button 7 | Headlights — or anything |
| **LOOK BACK** | Button 8 | Look back — or anything |

Both pedal bars are **analog** — the top of the bar is 100%, the bottom is 0%. Touch anywhere to
set the value, slide up and down to modulate without lifting off, release to snap back to zero
like a real pedal. That's what gives you partial throttle and trail braking, rather than
on/off.

The paddles are momentary: **one press is one gear change**, no matter how long you hold.

### Truck layout (phone web page)

Pick **Truck** on the start page, or in Settings, for Euro Truck Simulator 2 and American Truck
Simulator. Steering, pedals and the gear buttons use vJoy exactly as above. Everything else presses
the game's own default key, so there is nothing to bind:

| On the phone | Key | On the phone | Key |
|---|---|---|---|
| Left / right indicator | `[` `]` | Lights / High beam | `L` `K` |
| Horn (wheel hub) / Air horn | `H` `N` | Hazards / Wipers | `F` `P` |
| Retarder − / + | `'` `;` | Cruise | `C` |
| Engine / Park brake | `E` `Space` | Camera (next) | `9` |
| Trailer / Use or rest | `T` `Enter` | Map | `M` |

The switches only work while the game is the window in front, so they can never type into another
program; the phone says so if you press one too early. If you changed these keys in the game,
change them back or edit `KEYS` in `pc/game_keys.py`. Truck keeps its own steering feel, slower
than Racing by default.

### Football layout, up to four phones (phone web page)

Pick **Football** for EA SPORTS FC 26 or any other game that takes Xbox controllers. Each phone is a
controller of its own, so friends can scan the same QR code and play together on one PC. The phone
and the *Connect a phone* page both show who is which player.

| On the phone | Xbox | On the phone | Xbox |
|---|---|---|---|
| Move (stick appears under the thumb) | Left stick | Pass / Contain | `A` |
| Push past the ring, or **Sprint** | `RT` | Shoot / Tackle | `B` |
| Shield / Jockey | `LT` | Cross / Slide | `X` |
| Send run / Switch | `LB` | Through / Keeper | `Y` |
| Finesse / 2nd press | `RB` | Skills | Right stick |

This needs the free [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) driver on the PC, not
vJoy. A locked phone keeps its controller for two minutes, so the game is not interrupted. A phone
whose page is closed gives its place up after 20 seconds, or at once if someone is waiting. EA does
not say whether its anti-cheat accepts virtual controllers, so prefer offline Kick Off.

The six centre buttons are **held**, like the buttons on a real wheel: down while your thumb is
on them, up when it lifts. The labels are just the assignments most people reach for first —
they are plain joystick buttons 3–8, so bind them to whatever your game needs.

**Tap *Center* whenever you pick the phone back up.** It captures whatever angle you're
holding as the new straight-ahead, so you never have to hold the phone flat.

**Tap *Settings*** to tune the feel. Everything applies instantly and is saved on the phone:

| Setting | What it does | Default |
|---|---|---|
| Full lock | Degrees of tilt each way that reach full steering. Lower is twitchier. | 45° |
| Deadzone | Band around centre that reads as straight ahead, so a resting hand doesn't wander the car. Off by default: it is a band where the car does not respond at all, which feels like the steering sticking at centre. | 0% |
| Response curve | 1.00 is linear. Higher gives finer control near centre, still full lock at the edges. | 1.00 |
| Smoothing | Low-pass on the steering signal. Calms hand tremor, adds a touch of lag. | 0% |
| Invert steering | Flip left and right. | Off |
| Haptics | A short buzz on each shift, on each centre button, and when the PC link comes or goes. | On |

The settings screen shows a live steering preview, so tilt the phone while you drag a slider to
feel the difference. The defaults give the direct, unfiltered response the app has always had, so
every one of these is something you turn on rather than something you have to undo.

---

## Checking it works

`Win+R` → `joy.cpl` → select **vJoy Device** → **Properties**. Tilt the phone and slide the bars;
the X / Y / Z axes should move smoothly, buttons 1 and 2 should blink when you tap the paddles,
and buttons 3–8 should stay lit while you hold the centre buttons.
If that panel responds, your game will too.

---

## Troubleshooting

**The app says "Searching…" and never connects**

1. **Phone and PC must be on the same network.** Guest networks and "AP isolation" block the
   discovery the app relies on — use your normal WiFi.
2. **Windows Firewall.** Allow WheelBridge on **Private** networks. The giveaway for this one is
   the phone showing *Connected* while nothing moves in-game.
3. **A VPN or Private DNS on the phone** can block local discovery. Turn them off to test.

**It connects but nothing moves in-game**

Open `joy.cpl` (above). If the axes move there, the problem is your game's control bindings, not
VR-Steer. If they don't move, check vJoyConf has Device 1 configured with X/Y/Z axes.

**It drops out for a few seconds now and then**

Almost always the network. Prefer **5 GHz WiFi** over 2.4 GHz, and avoid running this over a
phone hotspot — a hotspot's power-saving is aggressive and it's not built for steady traffic.
Also set the app to **Unrestricted** battery usage (Settings → Apps → VR-Steer → Battery) so
Android doesn't throttle it.

**Two phones are open at once**

First come, first served. The first phone keeps the wheel until it disconnects: at once when its web
page is closed, or after 5 seconds of silence. A second phone in the browser says so and offers the
wheel when it is free. The Android app can't show this yet, so it says *Connected* but is ignored.

**Where are the logs?**

`%LOCALAPPDATA%\VR-Steer\wheelbridge.log` — or right-click the tray icon → *Open log file*. It
records what the receiver is doing and is the fastest way to see what went wrong.

---

## Building from source

Only needed if you want to change something — the release downloads above are already built.

### PC receiver

```powershell
pip install -r pc\requirements.txt
python pc\build_exe.py          # produces pc\dist\WheelBridge.exe
```

To rebuild the one-click installer you also need
[Inno Setup 6](https://jrsoftware.org/isdl.php) and `vJoySetup.exe` in the repo root
([get it from the vJoy project](https://sourceforge.net/projects/vjoystick/)):

```powershell
winget install JRSoftware.InnoSetup
python installer\build_installer.py    # produces installer\VRSteer-Setup.exe
```

You can also just run the receiver directly, no build step, which prints everything live —
handy while developing:

```powershell
python pc\receiver.py
```

### Android app

Open the **`android/`** folder in [Android Studio](https://developer.android.com/studio), let
Gradle sync, plug in your phone with USB debugging on, and press **Run**. Or from a terminal:

```powershell
cd android
.\gradlew.bat assembleDebug
# APK appears at android\app\build\outputs\apk\debug\app-debug.apk
```

Requires Android 7.0 (API 24) or newer. The app is locked to landscape.

<a name="ios"></a>
### Native iOS app

You don't need this to use an iPhone; the Safari version above covers that.

Swift sources are in `ios/VRSteer/`, but this client has **never been compiled or tested** — it
was written without a Mac available. Treat it as a starting point rather than a working app.
`ios/INFO-PLIST-ADDITIONS.md` lists the Info.plist keys you must add, and the two steering
constants you'll likely need to adjust on a real device.

### Testing without a phone

`pc/fake_sender.py` pretends to be the phone — it discovers the receiver the same way and runs a
scripted sequence so you can watch the axes move:

```powershell
# terminal 1
python pc\receiver.py
# terminal 2, once terminal 1 says "waiting for the phone..."
python pc\fake_sender.py
```

---

## How it works

The phone reads its orientation sensor at 100 Hz, converts the tilt to a steering value between
−1.0 and +1.0, and streams small JSON packets over UDP:

```json
{"steering": -0.42, "accel": 0.73, "brake": 0.0, "gear_up": false, "gear_down": false,
 "seq": 1234, "buttons": 5, "keys": 0}
```

`seq` counts up by one per packet so the PC can throw away anything that arrives late or out of
order — WiFi reorders more than you'd think, and a stale steering sample played after a fresh one
is a visible twitch. `buttons` is a bit mask of the six centre buttons (bit 0 = button 3).
`keys` is optional: a bit mask of the truck switches, in the order of `KEYS` in `pc/game_keys.py`.

The PC advertises itself over Bonjour/mDNS as `_wheelbridge._udp`, which is how the phone finds
it without you typing an IP. The receiver feeds each packet into **vJoy**, a virtual joystick
driver, and games read that like any other controller.

A few things it does to stay out of your way: it recovers on its own if vJoy is taken by another
program, keeps retrying at login until the network is ready, eases everything back to neutral
over 0.3 s if the phone goes quiet mid-corner (buttons release instantly; the axes glide rather
than snap), and refuses to run twice at once.

The phone also remembers the address that worked last time and starts streaming to it the instant
you open the app, so you are driving in about two seconds instead of waiting on discovery. Android's
mDNS can take a minute or simply never answer even on a healthy network, so discovery is treated as
a bonus rather than a requirement. While it is still catching up the pill reads **Reconnecting** —
the controls already work in that state.

The details, and why each of those exists, are in
**[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

---

## Project layout

| Path | What's in it |
|---|---|
| `pc/` | The receiver — Bonjour advertising, UDP listener, vJoy feed, tray app |
| `pc/web_bridge.py`, `pc/web/` | The iPhone web app, and the WebRTC link that feeds it into the receiver |
| `android/` | Android client (Kotlin + Jetpack Compose) |
| `ios/` | iOS client (SwiftUI, unbuilt) |
| `installer/` | Inno Setup script for the one-click installer |
| `design/` | UI design canvas source |
| `docs/` | Architecture notes and the original build briefs |

---

## Requirements

- **Windows** PC (the receiver and vJoy are Windows-only)
- **ViGEmBus** driver, only for the football layout
- **vJoy** driver — bundled with the installer, or
  [download separately](https://sourceforge.net/projects/vjoystick/)
- **Android 7.0+** phone with a gyroscope, or an **iPhone**, on the same WiFi as the PC
- Python 3.10+ and Android Studio, *only* if building from source

---

## Credits

Built on [vJoy](https://sourceforge.net/projects/vjoystick/) by Shaul Eizikovich, which does the
actual virtual-controller work on Windows.
