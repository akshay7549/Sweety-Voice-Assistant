# Sweety Windows 1.0.2 validation

Checked on 10 December 2026. These are observed development-laptop results,
not a promise of compatibility with every app, website or Windows device.

| Requested area | Implemented and checked | Remaining limits |
| --- | --- | --- |
| App workflows | Lost-response recovery re-observes the same step; uncertain writes/clicks are not blindly replayed. Native Calculator and owned editor/save-dialog restart/resume passed with every input sent once. Notepad++ saved-file content and the opened tab were verified. | Bounded observed-control workflows; unsupported/custom/elevated/protected controls can still stop. The Notepad++ test saves the file then opens it; it does not claim typing through Scintilla. |
| Voice | Offline capture uses speech classification rather than loudness alone, opens the microphone before readiness cue, and safely handles initial overflow. Generated quiet speech/noise checks passed. Owner's real mic test: wake → Calculator 7+2 → visible/spoken 9; room noise stayed quiet after stop. Windows sign-in startup enabled on the tested laptop. | Recorded speech/music vocals are not guaranteed to be distinguishable from a real person. Owner biometric verification remains disabled as requested. Reboot and other microphones require their own test. |
| WhatsApp Desktop | Existing saved-name chat/header lookup passed. Authorized hello draft was read back and Send accepted once. A single authorized voice-call button press was followed by owner-confirmed calling/ringing. Cursor defocus fixes draft/empty-composer OCR. | Send accepted is not delivery/read receipt; ringing is not an answered call. Automated call connection readback was inconclusive. Video calling was not exercised in this run. Layout/account changes can affect automation. |
| Chrome | Regular already-open tab text now read via accessibility. Previously selected stale documents are excluded by title/selection checks. Real isolated Chrome tab read/select/close and a packaged localhost form passed. Duplicate close targets were rejected. | CAPTCHA/login/DRM, inaccessible canvas content and site/network failures can require user action. No bypass or universal website-success guarantee. |
| Distribution and updates | Lite setup about 299 MB; Full offline edition retains the local AI model. Fresh-profile compiled dependency, Chrome and native-worker recovery checks passed. Existing laptop updated to 1.0.2 with settings/encrypted data preserved. Daily optional release checks and checksum-verified download support added. Signing script ready. | No clean second laptop/VM was available. No signing certificate was supplied, so artifacts are unsigned. Install downloaded updates after quitting Sweety. |
| Wake alarm | Daily 06:30 India Standard Time, default output, Heera en-IN, five repetitions; temporary sleep test resumed and all five repetitions completed with volume restored. Owner confirmed automatic wake without input. Missed starts only catch up within ten minutes. | One successful hardware test; shutdown, an absent signed-in session, unavailable output devices or different firmware/power policy are not covered. Catch-up is intentionally late recovery, not exact on-time wake. |

Regression suite: 276 tests passed, followed by the added daily-update-cache
check (four updater checks passed). All nine approved icon frames matched in
the installer. Tests and release source exclude owner keys, contacts, chats,
recordings and profiles. Personal acceptance logs remain under ignored build
directories and are not published.
