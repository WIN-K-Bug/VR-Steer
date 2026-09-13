# Android permissions and platform notes

The Android counterpart to [../ios/INFO-PLIST-ADDITIONS.md](../ios/INFO-PLIST-ADDITIONS.md).

## Declared in the manifest

| Permission | Why |
|---|---|
| `android.permission.INTERNET` | Opening the UDP socket to the PC. Required even for LAN-only traffic. |
| `android.permission.ACCESS_NETWORK_STATE` | Checking we're actually on a network. |
| `android.permission.ACCESS_WIFI_STATE` | `NsdManager` browsing over the local WiFi link. |
| `android.permission.CHANGE_WIFI_MULTICAST_STATE` | Holding a `WifiManager.MulticastLock` while discovering. Some devices drop inbound mDNS without it. |
| `android.permission.WAKE_LOCK` | Required by `WifiLock.acquire()`, which holds the radio in low-latency mode so it stops power-saving mid-drive. Without this permission the call throws and the app dies at startup. |

**All five are normal (install-time) permissions.** Android grants them at
install with no dialog. This is the big behavioural difference from iOS: there
is **no runtime prompt** to tap Allow on, and nothing for you to enable in
Settings. If discovery fails on Android, it is not a permission dialog you
missed.

`android.hardware.sensor.gyroscope` is declared as a `uses-feature` with
`required="false"`, so the app still installs on devices that expose rotation
data without a discrete gyro.

## Deliberately not requested

- **Location** (`ACCESS_FINE_LOCATION`). Some older mDNS approaches on Android
  needed it. `NsdManager` does not.
- **`NEARBY_WIFI_DEVICES`** (Android 13+). This covers Wi-Fi Aware, Wi-Fi Direct
  and RTT, not `NsdManager` service discovery. See troubleshooting below if
  discovery misbehaves on Android 13+.
- No sensor permission exists for `TYPE_ROTATION_VECTOR` or
  `TYPE_GAME_ROTATION_VECTOR` — only step-counting sensors need
  `ACTIVITY_RECOGNITION`.

## If the app never leaves "Searching..."

In rough order of likelihood:

1. **Phone is on a different network or a guest/AP-isolated SSID.** Client
   isolation blocks mDNS between devices. Many routers isolate the 2.4GHz guest
   band by default — put both on the same normal SSID.
2. **Windows Firewall.** Allow Python on **Private** networks. The classic
   symptom is the phone showing Connected while the PC console still says
   "waiting for the phone".
3. **A VPN is active on the phone**, or **Private DNS** is set. Both can stop
   mDNS from reaching the local link. Turn them off for testing.
4. **Android 13+ oddity.** If discovery still fails on a very new device, try
   adding `NEARBY_WIFI_DEVICES` (with `usesPermissionFlags="neverForLocation"`)
   and requesting it at runtime. Not needed on any documented path, listed here
   because it is the first thing to reach for if the platform surprises us.
5. **Multicast lock.** Already handled — the app acquires a
   `WifiManager.MulticastLock` in `onStart` and releases it in `onStop`. In
   theory `NsdManager` runs mDNS in a system daemon and shouldn't need it, but
   some devices drop inbound multicast without the lock held.

Check `adb logcat -s WheelClient` — the client logs the resolved host and port,
and logs resolve failures with their error code.

## Behaviour notes

- **Locked to landscape** (`android:screenOrientation="landscape"` in the
  manifest). A wheel app that auto-rotates while you tilt the phone is
  unusable, and rotation would otherwise recreate the Activity mid-drive.
  Remove that one attribute if you want it free.
- **Foreground only.** No background service, matching the iOS Phase 1 scope.
  Streaming stops in `onStop`, which also releases the socket.
- **Screen stays awake** while the app is open, via `FLAG_KEEP_SCREEN_ON` in
  `onCreate`. Remove that line if you'd rather it dozed.
