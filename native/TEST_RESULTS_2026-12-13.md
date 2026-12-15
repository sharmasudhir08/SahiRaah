# Android emulator tests, 13 December 2026

Setup: emulator AVD `sahiraah_test` (Pixel 6 profile, Android 14), debug APK, product backend on a local test port with a temporary database, console SMS. Screens driven through WebView devtools; hospital and dispatcher actions sent to the API by script. The end-to-end build used `capacitor.config.test.json` (cleartext); the strict config is restored.

| Check | Result |
|---|---|
| SOS to assignment and pre-alert | Pass |
| Hospital declines: new hospital shown on phone; accept recorded | Pass |
| Dispatcher override shown on phone | Pass |
| Map: patient, ambulance, hospital, route, pre-alert status | Pass after fixing double library load |
| Consent overlay blocks the app; refusal sends nothing | Pass after fix |
| Silent mode: research row stored, no advice, history or alert | Pass after fix |
| 30-second automatic alert from the symptom form | Pass after fix |
| Server stopped: alert queued, delivered within 30 s of restart | Pass |
| Alert older than 30 min dropped | Pass |
| Standalone package (no server): dials 108, says no alert was sent | Pass |
| Standalone debug APK | `dist/SahiRaah-standalone-debug.apk`, 5.5 MB; cold start about 1.0 s (4 starts, 0.89 to 1.12 s) |

Not tested: physical phone, SMS, speech input and output, release signing, iOS, real networks, battery use, web consoles in a browser.
