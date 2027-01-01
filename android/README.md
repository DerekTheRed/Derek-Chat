# Derek Chat for Android

The screens are in `app/src/main/assets/web`. `app/src/main/python/bridge.py` connects them to the same code that the
desktop app uses, which every build copies from `client/backend`, `client/utils` and `client/assets`.

## On GitHub

Push the whole project (`client`, `server`, `android` and `.github`) to a **private** repository. Open **Actions**, pick the
newest run, and download **DerekChat**. The APK is inside.

## On your own computer

On Linux, run `bash android/build-apk.sh`. It gets everything it needs besides Python 3.13, and leaves `DerekChat.apk` in `android/`.

Anywhere else, install Android Studio and Python 3.13, open the `android` folder, then choose Build > Generate App Bundles or APKs.

## Notifications that arrive right away

While an app is closed, only Google can wake it up, so this needs a free Firebase project of your own. Without one, the app
checks for messages every 15 minutes or so. Google only learns when a phone is woken up, never what for.

1. At https://console.firebase.google.com, make a project. It doesn't need Google Analytics.
2. Add an Android app to it, with the package name `chat.derek.app`. Put the `google-services.json` it gives you in
   `android/app/`, then build the app again.
3. In the project's settings, open Service accounts and generate a new private key. Save that file as `firebase.json` in
   `server/`, next to `main.py`, and restart the server. Keep it secret.

`.gitignore` leaves both files out of GitHub, so a build there doesn't have `google-services.json`. Build on your own computer, or remove
that line from `.gitignore` if the repository is private. Never add `firebase.json`.

## Signing

`app/signing.jks` is what proves an update is really yours. Keep it private, and don't lose it: without it, updates can't be
installed over the old app, and removing the app deletes its keys.
