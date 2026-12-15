# Android emulator test, 12 December 2026

Setup: Android emulator (Pixel 6 profile, Android 14 Google APIs, x86_64, WHPX), debug APK built from native/ with a local test server (port 8791, temporary database, demo mode, no SMS), connected through an adb tunnel (http://localhost:8791). Test-only native config (cleartext allowed); production config is kept in old/capacitor_config_before_test_2026-12-12.json.

| Check | Result |
|---|---|
| APK size (debug) | 4.2 MB (4,224,310 bytes) |
| Cold start (am start -W, emulator) | about 1.1 s |
| App shows server "Online", GPS fix after location permission | Yes (GPS +-5 m with an emulated fix) |
| SOS: countdown, GPS, alert to server, ambulance and hospital assigned, call screen to 108 | Yes (server received the incident; ambulance C060, Ram Manohar Lohia Hospital for an emulated New Delhi position) |
| Offline retry queue: connection removed, SOS pressed, connection restored | 3 of 3 trials: nothing reached the server while offline; the queued alert arrived 25 s after the connection returned (retry interval 20 s) |
| Defect found and fixed | The packaged app declared no location permission, so GPS could never work; ACCESS_FINE_LOCATION, ACCESS_COARSE_LOCATION, RECORD_AUDIO, MODIFY_AUDIO_SETTINGS added to the manifest (backup in old/AndroidManifest_before_location_2026-12-12.xml) |

Not tested: a physical low-end Android phone, SMS fallback on a device, speech input, iOS, release signing, any store listing, battery use, real network conditions. An emulator is not a low-end phone, so the timings are indicative only.
