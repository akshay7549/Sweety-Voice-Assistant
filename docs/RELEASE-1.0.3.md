# Sweety Windows 1.0.3

Voice, typed and Gemini Live commands can enable/disable individual features. Examples:

- WhatsApp calling band karo
- WhatsApp calling chalu karo
- WhatsApp feature band karo

The parser changes a feature switch; it does not place a call. A disabled feature is blocked across command paths. Enabling calls when the WhatsApp group was disabled does not re-enable unrelated messaging actions. Live-generated feature changes must match the actual user transcript.

The installer now asks for microphone, app/input, files, screen, camera, WhatsApp, email, browser, system, notifications, AI/cloud, local memory and shell permissions. Fresh optional choices are unchecked; startup and wake listening are opt-in. Existing profiles are preserved unless Review/replace is explicitly selected. Denied microphone access blocks wake, Live, manual listening, voice confirmation and enrollment capture. Windows privacy grants remain manual.

## Download

`Sweety-Windows-Setup.zip` contains `Sweety-Setup-Lite.exe`, `INSTALL.txt` and `SHA256SUMS.txt`. Extract all, then run the EXE once. This is the Lite edition: offline speech is included; the large offline conversation model is excluded. Use your own Gemini key/Internet for cloud conversation. Existing installed models remain available.

The old Full 1.0.2 release has its matching EXE and two BINs. Do not mix editions/versions. GitHub's 2 GiB per-asset limit prevents a single ZIP containing those approximately 2.81 GB Full installer files.

## Verification and limits

310 regression checks passed for the feature-control/permission changes. Four frozen initializer checks passed: fresh deny, selected access, existing-profile preservation and explicit permission replacement. The preceding local 1.0.2.3 build was installed on the development laptop, preserved settings/credential file hashes, passed installed self-check and ran as one background process. Version 1.0.3 keeps those changes with a stable public release number.

Checks use temporary profiles and mocks where appropriate. They do not establish reliable voice recognition on every microphone, universal app/site automation, biometric authentication or a clean second-machine installation. The installer remains unsigned. Personal keys, conversations, contacts, profiles, recordings and browser sessions are excluded from source and installer payloads.
