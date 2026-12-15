# SahiRaah native package (Android first)

Status 2026-12-12 (night): JDK 17 (Temurin) is installed, the Android command-line tools are in `C:\Android\sdk`, `JAVA_HOME`/`ANDROID_HOME` are set for the user, npm packages are installed and the Android project exists (`native/android`, synced). **A debug APK was built and tested on an emulator on 12 December 2026 (see TEST_RESULTS_2026-12-12.md).** The Android SDK licenses are accepted and the SDK, platform 34, build tools and an emulator image are installed. The current capacitor.config.json is a TEST-ONLY configuration (cleartext allowed; see TEST_BUILD_NOTE.txt). Restore the strict configuration from old/capacitor_config_before_test_2026-12-12.json before any release build. The app itself is the same web app (`index.html`); this folder only wraps it with Capacitor.

## Build steps (on a machine with Android Studio)
1. Install Node 20+, JDK 17 and Android Studio (SDK platform 34).
2. `cd native` then `npm install`.
3. Set the server address, for example PowerShell: `$env:SAHIRAAH_API="https://your-server.example"` (HTTPS is needed; Android blocks plain HTTP).
4. `npm run prepare-web` (copies the web app into `www/`), then `npm run add-android` (first time only), then `npm run sync`.
5. `npm run open-android`, then build a debug APK in Android Studio and test on a phone.
6. Test list before any pilot: install, first run offline, SOS button dials 108, location permission, voice input, mode banner and consent screen against a test server in each mode (demo, live, silent).

## Not done
- Signing key and Play Store listing (needs a developer account and a privacy policy).
- iOS build (needs a Mac and an Apple developer account).
- Geolocation and microphone permission strings, app icons and splash screens for the store.
- Any user or device testing.

## Finish the build (one-time, by the PI: accepting a license must be done by a person)
In PowerShell (a new window, so the environment variables are loaded):
```
& C:\Android\sdk\cmdline-tools\latestin\sdkmanager.bat --licenses        # press y for each
& C:\Android\sdk\cmdline-tools\latestin\sdkmanager.bat "platform-tools" "platforms;android-34" "build-tools;34.0.0"
cd native; $env:SAHIRAAH_API="https://your-server.example"; npm run sync
cd android; .\gradlew.bat assembleDebug      # APK: androidppuild\outputspk\debugpp-debug.apk
```
