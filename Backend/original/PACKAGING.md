# VoiceOS App Store Packaging

This document covers packaging VoiceOS as a premium desktop app for all major app stores (Microsoft Store, Apple App Store, and standalone Windows/macOS distribution).

## Overview

VoiceOS is a Windows desktop voice assistant written in Python (tkinter UI). It is packaged as:

1. **Standalone Windows executable** via PyInstaller (`voiceos.spec`) — the base artifact for all Windows distribution.
2. **MSIX package** — for Microsoft Store / Windows sideloading (Windows App SDK).
3. **macOS .app bundle** — for Apple App Store / macOS distribution (requires a Mac build host).

---

## 1. Standalone Windows Executable (PyInstaller)

### Build

From `Backend/original/`:

```powershell
pyinstaller voiceos.spec --clean --noconfirm
```

Output: `dist/VoiceOS.exe` (~180 MB single-file GUI executable, no console window).

### Spec file (`voiceos.spec`)

Key settings:

| Setting | Value | Purpose |
|---|---|---|
| `console` | `False` | GUI app — no terminal window |
| `upx` | `True` | UPX compression (smaller bundle) |
| `icon` | `None` | **TODO:** set to a `.ico` path for app-store quality |
| `codesign_identity` | `None` | **TODO:** set to your code-signing certificate |
| `excludes` | numpy, pandas, torch, etc. | Keep bundle small |

The spec lists all VoiceOS modules as `hiddenimports` so PyInstaller bundles them correctly.

### Test

```powershell
# Launch the exe
& ".\dist\VoiceOS.exe"
# It should open the VoiceOS floating bar UI.
```

### Icon (required for store submission)

Create `VoiceOS.ico` (or `.icns` for macOS) with at least these sizes:
- 16×16, 32×32, 48×48, 256×256 (Windows `.ico`)
- 16×16 … 1024×1024 (macOS `.icns`)

Then update `voiceos.spec`:

```python
icon="VoiceOS.ico",
```

---

## 2. MSIX Package (Microsoft Store / Windows)

MSIX is the modern Windows app-installation format used by the Microsoft Store and for sideloading.

### Prerequisites

- Windows 10/11 with the **Windows App SDK** installed
- `makeappx.exe` (from the Windows SDK / Windows App SDK)
- A code-signing certificate (for store submission and trusted sideload)

### Steps

```powershell
# 1. Build the VoiceOS.exe (see section 1)
pyinstaller voiceos.spec --clean --noconfirm

# 2. Create the MSIX package layout
mkdir package\files
Copy-Item dist\VoiceOS.exe package\files\

# 3. Add app icon + any assets to package\files\

# 4. Create AppxManifest.xml (see example below)

# 5. Package with makeappx
makeappx pack /d package\files /p VoiceOS.msix

# 6. Sign the package
signtool sign /a /f YourCert.pfx /p <password> /t http://timestamp.digicert.com VoiceOS.msix
```

### Example `AppxManifest.xml`

```xml
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         IgnorableNamespaces="uap">

  <Identity Name="VoiceOS" Publisher="CN=YourPublisher" Version="1.0.0.0" />

  <Properties>
    <DisplayName>VoiceOS</DisplayName>
    <PublisherDisplayName>Your Company</PublisherDisplayName>
    <Logo>Assets\VoiceOS.ico</Logo>
  </Properties>

  <Resources>
    <Resource Language="en-us" />
  </Resources>

  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.22621.0" />
  </Dependencies>

  <Capabilities>
    <Capability Name="internetClient" />
    <uap:Capability Name="microphone" />
    <uap:Capability Name="inputInjectionBrokered" />
  </Capabilities>

  <Applications>
    <Application Id="VoiceOS" Executable="VoiceOS.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements
          DisplayName="VoiceOS"
          Square150x150Logo="Assets\VoiceOS.png"
          Square44x44Logo="Assets\VoiceOS-44.png"
          Description="VoiceOS — premium desktop voice assistant"
          BackgroundColor="transparent">
        <uap:DefaultTile ShortName="VoiceOS" />
        <uap:SplashScreen Image="Assets\SplashScreen.png" />
      </uap:VisualElements>
    </Application>
  </Applications>
</Package>
```

### Store submission

1. Create a [Microsoft Partner Center](https://partner.microsoft.com/) account.
2. Submit the signed `.msix` (or `.msixupload`) package.
3. Complete store listing, screenshots, privacy policy, and age rating.
4. Microsoft reviews and publishes.

---

## 3. macOS App Bundle (Apple App Store / macOS)

macOS packaging **must be done on a Mac** (PyInstaller cross-compiles Windows→macOS poorly for tkinter/Cocoa). VoiceOS's tkinter UI can run on macOS with a Python+tcl/tk install.

### Build (on macOS)

```bash
# From Backend/original/
pyinstaller voiceos.spec --clean --noconfirm
```

The spec produces `dist/VoiceOS.app` when built on macOS (PyInstaller detects the platform).

### macOS `.app` structure

```
dist/VoiceOS.app/
  Contents/
    MacOS/VoiceOS        (executable)
    Resources/           (icon, tcl/tk, etc.)
    Info.plist
```

### Info.plist keys (app-store quality)

Set in the spec or post-processed:

- `CFBundleName` — VoiceOS
- `CFBundleDisplayName` — VoiceOS
- `CFBundleIdentifier` — com.yourcompany.voiceos
- `CFBundleVersion` / `CFBundleShortVersionString` — 1.0.0
- `LSUIElement` — `1` (menu-bar/background app, no dock icon if desired)
- `NSMicrophoneUsageDescription` — required for microphone access

### Code signing (macOS)

```bash
codesign --deep --force --sign "Developer ID Application: Your Company" \
  --entitlements entitlements.plist dist/VoiceOS.app
```

### Apple Notarization

```bash
xcrun notarytool submit dist/VoiceOS.app --apple-id <email> --team-id <team> \
  --wait --output-format json
xcrun stapler staple dist/VoiceOS.app
```

### App Store submission

1. Enroll in the [Apple Developer Program](https://developer.apple.com/support/enrollment/).
2. Create the app in App Store Connect.
3. Archive and upload via Xcode / `transporter`.
4. Submit for review.

---

## 4. Code Signing

Store submission requires a valid code-signing identity on every platform:

| Platform | Certificate type | Tool |
|---|---|---|
| Windows | Authenticode / Store signing cert | `signtool.exe` |
| macOS | Developer ID Application certificate | `codesign` + `notarytool` |

Never ship an unsigned executable to users — Windows SmartScreen and macOS Gatekeeper will block it.

---

## 5. Versioning

Keep version in sync across:

- `voiceos.spec` (EXE metadata / version resource)
- `AppxManifest.xml` (`Identity Version`)
- `Info.plist` (`CFBundleShortVersionString`, `CFBundleVersion`)
- Any `VERSION` file in the repo

Suggested scheme: `MAJOR.MINOR.PATCH` (e.g. `1.0.0`).

---

## 6. Publishing Checklist

- [ ] App icon created (`.ico` + `.icns` + PNG store assets)
- [ ] PyInstaller spec builds clean `VoiceOS.exe`
- [ ] Executable launches without errors (no missing-module crashes)
- [ ] `icon` set in `voiceos.spec`
- [ ] MSIX package builds and signs (`makeappx` + `signtool`)
- [ ] macOS `.app` bundle builds, signs, notarizes, staples
- [ ] Code-signing identities installed on build machines
- [ ] Store accounts created (Microsoft Partner Center + Apple Developer Program)
- [ ] Store listings drafted (description, screenshots, privacy policy)
- [ ] PACKAGING.md kept in sync with the build pipeline

---

## 7. Next Steps

1. Create the VoiceOS app icon and add it to `voiceos.spec`.
2. Build and test the MSIX package on Windows.
3. Set up a macOS build host for the `.app` bundle.
4. Obtain code-signing certificates for both platforms.
5. Submit to Microsoft Store and Apple App Store.
