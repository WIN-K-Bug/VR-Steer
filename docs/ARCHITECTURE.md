# How VR-Steer works internally

Design decisions, failure modes and the reasoning behind them. You do not
need any of this to *use* VR-Steer — see the [README](../README.md) for that.

---

## Running the receiver automatically (no terminal)

This is the manual/development path; the installer above does all of it for
you. [pc/tray_app.py](../pc/tray_app.py) runs the same `receiver.py` loop with no
console window — a tray icon instead, plus a log file and balloon notifications
for errors. The Bonjour advertising, UDP listening, vJoy feed, 0.5s failsafe and
busy-port handling are all unchanged; only where the output goes is different.

**Build the exe:**

```powershell
pip install -r pc\requirements.txt
python pc\build_exe.py
```

Produces `pc\dist\WheelBridge.exe` (~46 MB, no Python needed to run it).
Double-click it once to confirm a tray icon appears.

**Install auto-start:**

```powershell
python pc\install_autostart.py
```

That drops a shortcut in
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\WheelBridge.lnk`.

**Remove auto-start:**

```powershell
python pc\install_autostart.py --remove     # or untick it in Task Manager > Startup
python pc\install_autostart.py --status     # check what's currently installed
```

Removing the shortcut doesn't stop a copy that's already running — quit that
from the tray menu.

### Tray menu

Right-click the icon for the current status, the last steering/accel/brake
values with packet rate, and the vJoy state; plus **Show status notification**,
**Open log file**, and **Quit**. The icon is grey at startup, amber while
waiting for the phone, green while packets are flowing, red on error.

### Startup timing at login

The receiver used to fail hard if anything it needed wasn't ready yet. At
Windows login that meant it died before writing a single log line, so an
autostart failure left nothing at all to diagnose. Now:

- The process logs `--- WheelBridge process starting ---` **before importing
  anything**, so even a crash during imports is recorded with a full traceback.
  `sys.excepthook` and `threading.excepthook` catch anything later.
- It waits `STARTUP_DELAY` (5s) before touching the network or vJoy.
- Binding the UDP port, registering Bonjour and opening vJoy are retried every
  `STARTUP_RETRY_INTERVAL` (3s) for `STARTUP_RETRY_WINDOW` (60s), logging each
  failure with its cause.
- After that window it keeps retrying every `SLOW_RETRY_INTERVAL` (30s)
  indefinitely rather than exiting, so it recovers unattended if a VPN, network
  adapter or a competing instance sorts itself out later.
- vJoy is treated as a *soft* requirement: it's retried during the 60s window,
  but past that the receiver comes up in print-only mode as it always did,
  rather than waiting forever for a driver that may not be installed.

All constants are at the top of [pc/receiver.py](../pc/receiver.py). The 0.5s
data-dropout failsafe is untouched — that's runtime behaviour, not startup.

### vJoy recovers for the whole session

vJoy can be reclaimed by other software at any time — joy.cpl's test panel, a
game's controls screen, vJoyConf, a driver restart. Losing it used to drop the
receiver into print-only mode permanently, fixable only by restarting.

Now a loss arms the same retry cadence the startup path uses
(`STARTUP_RETRY_INTERVAL` for the first `STARTUP_RETRY_WINDOW`, then
`SLOW_RETRY_INTERVAL`, indefinitely). Each attempt is logged, and recovery logs
`vJoy reconnected after N attempt(s)` and raises a notification. Everything else
— UDP receipt, Bonjour, the failsafe, the live values — carries on untouched
while the device is down.

The same arming happens when the receiver *starts* without a device, so a
print-only start also keeps trying rather than staying dead.

**Why the loss looked like it was caused by the phone connecting:** vJoy is only
written when there is something to write. After the startup probe, the next
write is the first packet from the phone. Anything that reclaimed the device in
between was invisible until that moment — so the phone connecting was when the
problem was *noticed*, not what caused it. Detection is still at first write;
what changed is that it now recovers instead of giving up.

### Only one instance runs at a time

The retry logic above can't tell "the network stack isn't up yet" from "another
copy already owns the port" — both surface as a bind failure, and retrying is
only right for the first. So a **named mutex** is taken before any of that
starts:

- Acquired → carry on into the settle delay and readiness retries as normal.
- Already held → log `another instance is already running (pid N) -- exiting`
  and quit immediately, no retrying.

Windows releases a mutex when the owning process dies *however* it dies, so a
Task Manager kill leaves nothing stale behind and the next launch starts
cleanly. The `wheelbridge.pid` file beside the log is advisory only — it exists
so the log can name the holder, and never decides anything.

This applies to `WheelBridge.exe`. Running `python pc\receiver.py` by hand
is unaffected: it's a visible console you can Ctrl+C, not something that can pile
up invisibly.

### Where errors go now

There's no console, so problems surface two ways:

- **A balloon notification** for anything that would have been fatal or
  invisible — vJoy unavailable, port already in use, an unexpected crash.
- **A log file** at `%LOCALAPPDATA%\VR-Steer\wheelbridge.log`, rotated at 1 MB.
  It records startup, the phone connecting, failsafe events, malformed packets,
  and a one-line heartbeat each minute while traffic flows.

Malformed packets are logged but deliberately never raise a balloon — a burst of
them would otherwise bury the desktop.

If the port is already in use (say you also started `receiver.py` by hand), the
new copy shows the balloon, writes the reason to the log, and exits rather than
sitting in the tray doing nothing.

### Startup folder, not a Windows Service

A Service runs in session 0, which has no interactive desktop: there'd be no
tray icon at all, and feeding a vJoy device from session 0 is unreliable. Both
halves of this need to live in your logged-in session, which is what the Startup
folder gives — and it stays visible in Task Manager > Startup, so it's easy to
find and disable later.

## Notes on choices

- **Steering pipeline (Android `MotionReader`):** every stage is a pure
  function of the raw angle and a `WheelSettings` value, in this order:
  wrap the delta into ±π → optional invert → divide by the lock angle and
  clamp → deadzone with rescale → curve → exponential smoothing. The deadzone
  is rescaled (`(|x| − dz) / (1 − dz)`) rather than clipped so the output
  starts from 0 at the deadzone edge and still reaches 1.0 at full lock; a
  plain clip leaves a step you have to jump over on every corner entry. The
  curve is `|x|^curve` with the sign restored, so it changes the middle of the
  range and never the extremes. Smoothing runs on the shaped output, not the
  raw angle, which sidesteps the wrap-around problem entirely. Settings live
  in `SharedPreferences` (`vrsteer_settings`) and stream into the reader as a
  `StateFlow`, so a slider on the settings screen changes the very next
  sample.
- **Roll wrap:** held like a wheel the phone's roll sits near ±π, where the
  value wraps. `wrappedDelta` folds the delta back into ±π first, otherwise
  crossing that point snaps steering to full opposite lock.
- **Pedals** use raw pointer events, not a tap or drag gesture, so the value
  comes from the first touch and every movement after it.
- **Sequence numbers:** each packet carries `seq`, incremented per send. The
  receiver drops a packet whose `seq` is at or below the last one seen
  (`is_stale`) — a late or reordered UDP datagram applied after a fresher
  one is a visible twitch. A jump backwards of `SEQ_RESET_GAP` (1000) or
  more is a restarted client and is accepted; the counter is also forgotten
  on a peer change and after a signal loss, so an app restart never gets
  held to the old numbering. Clients that don't send `seq` skip the check.
- **Extra buttons:** `buttons` is a 6-bit mask, bit 0 = vJoy button 3. These
  are *held*, mirroring the mask directly; only bits that changed are written
  to the driver. The receiver asks the DLL how many buttons Device 1 has
  (`GetVJDButtonNumber`, reached via `pyvjoy._sdk._vj` because the wrapper
  doesn't expose it) and masks off anything the device lacks, so a 2-button
  configuration keeps working with the paddles alone.
- **Dropout failsafe:** if no packet arrives for 0.5s (`SIGNAL_TIMEOUT`), all
  buttons release immediately and the three axes ease to neutral over 0.3s
  (`FAILSAFE_RAMP_SECONDS`, driven from `VJoyFeed.tick()`; the receive loop
  shortens its socket timeout to `RAMP_TICK` while ramping so the ramp is
  ~15 steps rather than 3). Snapping from full lock to centre on a
  half-second WiFi blip was exactly the jolt that puts a car in the wall.
  A packet arriving mid-ramp cancels it and takes over. The console prints
  `-- signal lost, easing to neutral --`, then `-- signal back --` when
  packets resume. `recenter()` is still the instant version, used at
  shutdown.
- **Tuning defaults are neutral, and that is deliberate.** Deadzone and
  smoothing both ship at 0, so an untouched install behaves exactly like the
  app did before the settings screen existed. They were briefly defaulted to
  3% and 25%, which was a mistake: a 3% deadzone at the default 45-degree
  lock is a 2.7-degree band where the car does not respond at all, and since
  the readout only shows two decimals the visibly-stuck-at-0.00 region grew
  about sevenfold, from roughly 0.45 degrees of tilt to 3.1. It was reported
  from real driving as the steering "staying at 0.00 longer while tilting",
  which is precisely what a deadzone is. A filter that makes the wheel ignore
  genuine movement is something a driver should switch on, never something
  they have to discover and undo. A unit check asserts these stay at 0.
- **Discovery is not trusted to work.** On the network this was built on,
  Android's `NsdManager` regularly reports discovery started and then never
  calls `onServiceFound` — measured going 90 seconds with nothing while a
  desktop mDNS browser resolved the same service in under a second, with
  both devices on the same access point and ordinary unicast (ping) working
  fine at 4 ms. There is no "I gave up" callback, so two things compensate:
  `EndpointCache` stores the last address that worked and the send loop
  starts streaming to it the moment the app opens (UDP needs no handshake,
  so there is nothing to wait for), and a watchdog tears discovery down and
  restarts it every 15 seconds until something resolves. Measured effect:
  connected in about 2 seconds instead of 42–90+. Discovery still runs and
  still wins when it answers, which is what corrects the address if the PC
  moves. The pill shows `Reconnecting to NAME` in that state, because
  claiming `Connected` before mDNS confirms would be a guess.
- **Control state is pushed with `snapshotFlow`, never `SideEffect`.** A
  `SideEffect` only runs after a recomposition, and Compose only recomposes
  for state that something actually *reads during composition*. The extra
  button mask was read solely inside the effect, so pressing a centre button
  changed it and nothing was ever sent. It looked fine in testing only
  because the steering readout recomposes constantly as the phone moves —
  resting the phone flat on a desk made button presses disappear entirely.
  `snapshotFlow` observes the state itself, so every change is pushed
  whether or not it is drawn.
- **Extra buttons the device may not have.** `pyvjoy`'s `SetBtn` *raises*
  for a button number the device lacks, which is indistinguishable from
  losing the device — so an optimistic guess would turn a handbrake press on
  a 2-button vJoy into a disconnect-and-retry loop mid-race. The count is
  probed via `GetVJDButtonNumber`, an unreadable count means assume none,
  and a refusal at any point drops just that button for the session
  (`_forget_missing_button`) rather than reporting a dead device.
- **The iPhone web app uses WebRTC, not WebSockets.** A browser cannot send
  UDP, and a WebSocket is TCP: one lost WiFi packet stalls everything behind
  it. `web_bridge.py` accepts an unordered data channel with zero retransmits
  and forwards each message unchanged to the receiver's own UDP port, so
  sequence checks, shifter pulses and the failsafe exist once. Each connection
  gets its own forwarding socket; with a shared one, a reloaded page restarts
  `seq` at 1 and gets discarded as stale. The page sends from inside the
  sensor and touch events rather than on a timer, and draws afterwards.
- **The web UI is pinned to the phone's body.** Safari can rotate the page
  mid-corner and a page cannot stop it, so `layout()` counter-rotates: nothing
  moves under your thumbs and the steering sign stays constant.
- **One driver at a time.** The loop used to obey whichever packet came last,
  so two open phones made the car flick between them. `Seat` makes it first
  come, first served across the web app and the Android app. The driver keeps
  the wheel until `SEAT_HOLD_SECONDS` of silence, which is longer than the
  failsafe so a WiFi blip does not cost them the wheel; closing the web page
  sends `"q"` and frees it at once. Later phones get a 409, poll `/seat/<id>`
  and must tap to take over, so a phone lying on a table never does.
- **The PC's address is watched, not read once.** Started at login before WiFi
  is up, the receiver used to advertise 127.0.0.1 until restarted. `Presence`
  re-registers Bonjour and moves the web app whenever the address changes.
- **One certificate for every network** (`web-cert.pem`). Phones accept the
  certificate itself, so replacing it brings the warning back and cuts off open
  pages. It is kept when the address changes, even though it names the old one.
- **Connecting is guided on both devices.** The QR code opens `web/hello.html`
  over plain http, which needs no certificate, so it can explain the warning
  before the phone meets it, in that browser's own words. It skips itself when
  a fetch of `/ok` shows the certificate was already accepted. Meanwhile
  `connect_page.py` serves `web/connect.html` on 127.0.0.1 with the current
  code and the phone's progress. Launching the exe while it is running opens
  that page.
- **The web app prefers port 443.** Windows reserves blocks of ports that move
  between restarts, on some PCs anywhere from 1024 up, and refused 5443 that
  way. `HTTPS_PORTS` lists the fallbacks.
- **`pyopenssl<26.5`:** with 26.5.1 aiortc's DTLS handshake never completes;
  25.1, 25.3 and 26.4 all work. Retest before lifting the pin.
- **Haptics** go through `View.performHapticFeedback`, not the Vibrator
  service: no `VIBRATE` permission, and the phone's own touch-feedback
  setting is respected. Shifts and connection changes use `CONFIRM` /
  `REJECT` on API 30+, with older constants as fallback.
- **vJoy unavailable** degrades to print-only rather than exiting, so a vJoy
  problem stays distinguishable from a phone problem.
- **No `SO_REUSEADDR`:** on Windows it would let a second copy of the script
  bind the same port and silently steal half the packets. It now fails loudly.
- **`DriverMatch()` is not called** — pyvjoy's binding for it is broken and
  segfaults (access violation) on this setup. Everything else in the library
  works fine.
- **Don't hardcode `127.0.0.1` in test scripts.** This machine runs Microsoft
  Store Python, which lives in an AppContainer with loopback isolation: UDP to
  `127.0.0.1:5005` is silently dropped, while the same packet to the LAN address
  arrives fine. `fake_sender.py` is immune because it uses Bonjour discovery,
  which returns the LAN address — another reason discovery beats a hardcoded IP.

## What was verified here, and what wasn't

**Phase 1:** Bonjour discovery resolved host and port automatically; 115/115
streamed packets arrived and printed; malformed packets are skipped without
killing the receiver; a duplicate receiver fails loudly. Steering normalization
checked against a port of the Swift function, including the wrap case.

**Phase 2**, driven with a UDP stand-in for the phone and read back through
`winmm.joyGetPosEx` — the same API the Game Controllers panel uses:

| Check | Result |
|---|---|
| X axis moves left < centre < right | PASS |
| Full left / right hit axis min / max | PASS |
| Centre lands at midpoint | PASS |
| Half-left sits between left and centre | PASS |
| Accel 0/0.25/0.5/0.75/1.0 → Y axis proportional and strictly increasing | PASS |
| Brake 0/0.33/0.66/1.0 → Z axis proportional | PASS |
| Accel and brake independent; buttons 1 and 2 stay idle | PASS |
| Old boolean pedals still parse (`float(True) == 1.0`), so a stale client keeps working | PASS |
| Failsafe recentres axis and releases buttons | PASS |
| vJoy busy → clear error, print-only, no crash | PASS |

Axis mapping unit-checked at 8 points including out-of-range clamping.

**`fake_sender.py`**, run against a live receiver while sampling the stick at
50Hz through `joyGetPosEx` (1499 samples over the full sequence):

| Check | Result |
|---|---|
| Discovery found the receiver over Bonjour, no hardcoded address | PASS |
| Stage 1 reached full left (X=0) and full right (X=65535), crossed centre | PASS |
| Stage 1 rose then fell as a clean triangle, buttons dark throughout | PASS |
| Stages 2/3/4 produced button states 1, 2, and 3 respectively | PASS |
| Pedal stages held the axis at centre | PASS |
| Stage 5 held full-right with both buttons before going silent | PASS |
| Failsafe recentred axis and released buttons, then recovered on resume | PASS |
| Measured failsafe delay: 0.531s and 0.532s (design: 0.5s + 0.1s poll tick) | PASS |

**Android client**, verified as far as is possible without the device:

| Check | Result |
|---|---|
| `normalize()` matches the Swift `MotionManager` at all 7 cases, wrap included | PASS |
| Exact packet bytes the Kotlin builder emits are accepted by the live receiver | PASS |
| Those packets drive X axis and buttons 1/2 correctly end to end | PASS |
| All project XML well-formed | PASS |

**Packaged tray build**, tested by launching the real `WheelBridge.exe`:

| Check | Result |
|---|---|
| Console output identical pre/post observer refactor, across every event path | PASS |
| exe starts with no console and writes its log | PASS |
| Advertises over Bonjour and is discoverable | PASS |
| Acquires vJoy; full left → X=0, full right + pedals → X=65535, buttons 1+2 | PASS |
| 0.5s failsafe still recentres inside the packaged build | PASS |
| Startup logs a line *before* imports; a poisoned import is captured with a full traceback | PASS |
| Port occupied at startup → retries with the cause logged, does not exit | PASS |
| Frees the port → binds and reaches the vJoy line unattended | PASS |
| Receive-loop console output unchanged vs. before the retry work (one new startup line) | PASS |

**Installer script**, checked statically (Inno Setup isn't installed here, so it
has not been compiled):

| Check | Result |
|---|---|
| Both bundled payloads exist at the paths the script references | PASS |
| `[Code]` begin/end and comment braces balanced | PASS |
| No implicit string concatenation (a Pascal Script compile error) | PASS |
| Every `Check:` function referenced is defined | PASS |
| vJoy predicate correctly reports INSTALLED on this machine, so a run here would skip the driver step | PASS |

**Not verified:** `VRSteer-Setup.exe` has never been compiled or run — Inno
Setup isn't installed on this machine, so the `.iss` has had static review but
no compiler pass. The Swift client has never been compiled — no Mac. The iPhone
web app has steered a game from a real phone on one WiFi network; pedals,
buttons, long sessions and two real phones at once have not been tried. The auto-start shortcut was not installed
on this machine — that's yours to run and reboot-test.

**Testing gotcha for future harnesses:** `winmm.joyGetPosEx` returns default
values (centre, no buttons) until the device latches on first access, so the
first read in a fresh process is stale. Discard one read before asserting —
`fake_sender`-style continuous sampling is unaffected.
