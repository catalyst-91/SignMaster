# Android release signing

The Android player is signed in GitHub Actions. The key never goes in the repository: the build
reads it from repository secrets.

## Secrets

Add these under **Settings → Secrets and variables → Actions**:

| Secret | Contents |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | The upload keystore, base64-encoded on one line |
| `ANDROID_KEYSTORE_PASSWORD` | Keystore password |
| `ANDROID_KEY_ALIAS` | Key alias, for example `signmaster-upload` |
| `ANDROID_KEY_PASSWORD` | Optional; defaults to the keystore password |

With the secrets set, every players build produces:

- `signmaster-player.apk`: signed release APK, for installing directly or through an MDM;
- `signmaster-player.aab`: signed Android App Bundle, for uploading to Google Play.

Without them, the build makes a debug APK and shows a warning, so forks and pull requests still
build. The version code is the workflow run number, so each upload to Play is higher than the
last; the version name is the release tag without the `v`.

## Making your own key

```bash
keytool -genkeypair -v -storetype PKCS12 -keystore signmaster-upload.jks -alias signmaster-upload -keyalg RSA -keysize 4096 -validity 10950
```

```bash
base64 -w0 signmaster-upload.jks > ANDROID_KEYSTORE_BASE64.txt
```

On macOS use `base64 -i signmaster-upload.jks` instead.

## Building locally

```bash
export SIGNMASTER_KEYSTORE=$PWD/signmaster-upload.jks SIGNMASTER_KEYSTORE_PASSWORD='…'
```

```bash
node platforms/package.mjs android && cd platforms/android && gradle assembleDirectRelease bundlePlayRelease
```

## Losing the key

New Play apps use Play App Signing: Google holds the key that signs what users install, and this
key only proves uploads come from you. If it's lost or leaked, ask Google Play support to reset
the upload key. APKs installed outside Play (USB, MDM) can only be updated by an APK signed with
the same key, so keep a safe copy.
