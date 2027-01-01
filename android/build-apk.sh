#!/usr/bin/env bash
# Builds the Android app on Linux. Run it with "bash build-apk.sh", from any folder. The first time, it downloads Java 21
# and Android's build tools into your home folder. At the end it installs the app, if a phone is plugged in with USB
# debugging on.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
client="$here/../client"
sdk="${ANDROID_HOME:-$HOME/Android/Sdk}"
apk="$here/DerekChat.apk"
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\n\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname -m)" = x86_64 ] || fail "Android's build tools only run on ordinary 64-bit Intel and AMD computers."
for tool in curl unzip tar; do
    command -v "$tool" > /dev/null || fail "Install $tool first, then run this again."
done
if ! command -v python3.13 > /dev/null; then
    fail "Python 3.13 is missing. On Fedora, run \"sudo dnf install python3.13\", then run this again."
fi
[ -d "$client/backend" ] || fail "The client folder has to be next to the android folder."
if [ ! -d "$client/assets" ]; then
    fail "There's no assets folder in $(realpath "$client"). Copy yours there first, or the app won't have its fonts, sounds and icon."
fi

# Gradle needs Java 17 to 24, and Fedora's own can be newer
java_works() { [ -x "$1/bin/javac" ] && "$1/bin/javac" -version 2>&1 | grep -qE '^javac (17|18|19|2[0-4])([. ]|$)'; }
if [ -z "${JAVA_HOME:-}" ] || ! java_works "$JAVA_HOME"; then
    JAVA_HOME="$HOME/jdk21"
    if ! java_works "$JAVA_HOME"; then
        say "Downloading Java 21 into $JAVA_HOME"
        mkdir -p "$JAVA_HOME"
        curl -fL "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse" | tar xz -C "$JAVA_HOME" --strip-components=1
        java_works "$JAVA_HOME" || fail "Java 21 didn't download properly. Delete $JAVA_HOME and try again."
    fi
fi
export JAVA_HOME ANDROID_HOME="$sdk"

manager="$sdk/cmdline-tools/latest/bin/sdkmanager"
if [ ! -d "$sdk/platforms/android-36" ] || [ ! -d "$sdk/build-tools/35.0.0" ] || [ ! -d "$sdk/platform-tools" ]; then
    if [ ! -x "$manager" ]; then
        say "Downloading Android's tools into $sdk"
        temp="$(mktemp -d)"
        trap 'rm -rf "$temp"' EXIT
        curl -fL -o "$temp/tools.zip" https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
        unzip -q "$temp/tools.zip" -d "$temp"
        mkdir -p "$sdk/cmdline-tools/latest"
        cp -r "$temp/cmdline-tools/." "$sdk/cmdline-tools/latest/"
    fi
    say "Google asks you to accept its licenses. Type y and press Enter for each one."
    "$manager" --licenses
    "$manager" "platforms;android-36" "build-tools;35.0.0" "platform-tools"
fi

[ -f "$here/app/google-services.json" ] || say "There's no google-services.json, so notifications can take 15 minutes or more. See README.md."
say "Building"
cd "$here"
bash ./gradlew assembleRelease
cp app/build/outputs/apk/release/app-release.apk "$apk"
say "Done. The app is at $apk"

adb="$sdk/platform-tools/adb"
if "$adb" devices 2> /dev/null | grep -qE '[[:space:]]device$'; then
    say "Installing it on your phone"
    "$adb" install -r "$apk" || fail "It couldn't be installed. If it says the signatures don't match, this folder has a different app/signing.jks than before."
else
    echo "To install it, send that file to your phone and open it. Or plug the phone in with USB debugging on, and run this again."
fi
