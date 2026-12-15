# Android emulator retest after the priority 1 fixes, 15 December 2026 (D-122, D-123)

Setup: emulator AVD `sahiraah_test` (Pixel 6 profile, Android 14), debug APK rebuilt from the corrected web app (test configuration with cleartext to `http://localhost:8791` through `adb reverse`), product backend on port 8791 with a temporary database (`%TEMP%\sj_e2e`), console SMS, demo mode. Screens driven through the WebView devtools port by `native/e2e/emulator_retest.js`; hospital actions and ambulance availability were set by script. JDK: Temurin 17.0.21.1 (zip, SHA-256 checked) in `C:\Android\jdk17`, because this PC had no Java.

| Check | Result |
|---|---|
| E1 SOS with a position: alert reaches the server, ambulance assigned, step 1 | Pass |
| E2 no position: no alert sent, "location not found, call 108", no steps | Pass |
| E3 no ambulance free: phone says call 108, no "Ambulance assigned" step | Pass |
| E3b server marks no_ambulance and still chooses a hospital | Pass |
| E4 low severity: no ambulance requested, hospital notified, phone shows the hospital-only steps | Pass |
| E4b no hospital reply after 7 s: step stays at 0 (no 4-second timer) | Pass |
| E4c hospital accepts: step moves to "Hospital is ready" | Pass |
| E5 medium severity: ambulance assigned, ambulance steps | Pass |
| E6 hospital declines, no other ambulance free: same crew, new hospital | Pass |
| E6b phone shows the new hospital | Pass |
| E7 no address lookup after refusal or in silent mode; lookup works in demo mode | Pass |

11 of 11 passed (first run: 9 of 11, E1 timed out on a cold server and E2 was spoiled by it; the script now waits for delivery). Results file: `native/e2e/emulator_retest_results.json`.
Rerun on 15 December 2026 after the threshold correction to 0.0149 (D-124): 11 of 11 again. Not tested: physical phone, SMS, speech, release signing, iOS, real networks, battery, web consoles, the Hindi text, the SMS fallback.
Packages: `native/dist/SahiRaah-standalone-debug.apk` (rebuilt, strict network setting, no server address, 5.4 MB, service-worker cache sj22), `native/dist/SahiRaah-emulator-test-debug.apk` (test configuration, cleartext). Previous packages are in `old/before_apk_rebuild_2026-12-15/`. `capacitor.config.json` was restored to the strict configuration.

## Addendum 2026-12-16 (D-125): priority 2 fixes
Both packages rebuilt (cache sj23). Emulator retest: 14 of 14 (E1 to E7 as before; E8 expired queued alert removed, remembered and warned; E8b warning returns from storage; E9 new case clears AVPU, GCS, red flags and condition). Standalone package strict, no server address; test package cleartext to localhost:8791.

## Addendum 2026-12-16 (D-126): priority 3 fix
Packages rebuilt (cache sj24). Emulator retest 15 of 15 (E10: tracking with the id alone returns 403, with the phone's key 200). Standalone package strict, no server address.
