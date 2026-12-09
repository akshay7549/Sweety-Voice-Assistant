# Sweety Windows installer

The local build produces a single-file `Sweety-Setup.exe` installer for Windows 10/11 on Intel/AMD x64. Python is bundled. The Full component selection includes the offline Whisper base model and Qwen3-4B conversation model; no model download is needed after transferring this installer. The compiled file is large because it includes those models.

GitHub Releases use the same payload with `Sweety-Setup.exe`, `Sweety-Setup-1.bin` and `Sweety-Setup-2.bin`. Download all three into one folder and run the EXE. See [QUICKSTART.md](QUICKSTART.md).

## Browser playback recovery

Sweety uses installed Google Chrome with its sandbox enabled and normal Chrome component updates allowed. Ordinary pages use the native viewport. A visible media player that previously started and then reports a playback error can receive one automatic safe page reload, with position restored where supported. Recovery is only marked verified after two observations of advancing playback time. Persistent errors do not cause reload loops; a page gets at most one attempt per five minutes.

Edited fields, document POST, login/payment/verification pages and protected video are not automatically reloaded. Sweety does not clear cookies, bypass DRM/CAPTCHA/login, weaken browser security, force autoplay, or guarantee an unavailable/incompatible website will work. Say `video status batao` or `video theek karo` for an explicit diagnosis/retry in the current Sweety browser. Pausing Sweety also pauses automatic recovery. `tools/test_browser_media_windows.py` tests this against generated local video, transient/persistent failures, unsaved form protection and one-minute steady playback; it does not certify arbitrary third-party websites.

## Sign-in and ready beep

For building the installer on this Windows host, PowerShell 7 is preferred for Authenticode verification. The builder still requires a Valid Microsoft signature and checks the publisher; it does not bypass signature validation when legacy Windows PowerShell returns an empty result.

The Windows sign-in option creates a visible, least-privilege Task Scheduler logon task for the current user, with a five-second configured delay, battery operation allowed and bounded restart on failure. It replaces the delayed duplicate Startup-folder shortcut. Unchecking startup removes that owned task. Uninstall cleanup only removes a task targeting the application being uninstalled; another Sweety installation is preserved. Setup retains its legacy shortcut as a fallback if task registration is unavailable. Windows must be signed in; this is not pre-login/lock-screen control.

After `Hey Sweety`, wait for the ready beep. The popup shows connecting/preparing until both Gemini Live and the first microphone frame are ready. Local `voice-health.json` stores phases and numerical audio levels, never audio, transcript text or keys, to distinguish connection delay, muted/quiet input and recognized speech.

## Reminder options

Open EL Studio → Tasks & reminders for reminder text, optional date, 24-hour time, repeat and timezone. Repeats include daily, weekdays, a monthly day, or an interval in minutes. The default timezone is Asia/Kolkata (India). A monthly reminder on the 31st skips months without a 31st; the actual next date is returned when saved.

Voice examples: `roz subah 8 baje dawa yaad dilana`, `har Monday subah 10 baje meeting yaad dilana`, `har 15 minute paani peena yaad dilana`, `kal shaam 6 baje call yaad dilana`, or `25/12/2027 shaam 6 baje bill yaad dilana`. Ambiguous `8 baje` needs subah/shaam. `mere reminders dikhao` lists pending reminders; `reminder cancel karo dawa` cancels an exact unique title, or supply its listed ID if duplicates exist.

Reminder jobs persist in the local profile across restarts. Alerts appear as a separate small notification with a system chime and a five-minute snooze; they do not open the microphone conversation or steal app focus. Reminders can alert while the assistant is paused, without changing that paused state. Windows must be awake and Sweety running for on-time alerts. After shutdown, missed occurrences coalesce into one alert on the next launch rather than replaying every repeat. The app does not wake a powered-off/sleeping laptop. `tools/test_reminders_windows.py` tests the real form, repeat alerts and cancellation using isolated data.

## Optional Windows wake alarm

The separate `tools/setup_wake_alarm.ps1` helper registers a current-user Windows Task Scheduler alarm with WakeToRun enabled. It is independent of the app reminder list, dashboard and Internet. From the project directory, run:

```powershell
.\tools\setup_wake_alarm.ps1 -Mode Install -Hour 6 -Minute 30 -RepeatCount 5 -Text 'Time to wake up.'
.\tools\setup_wake_alarm.ps1 -Mode Preview
.\tools\setup_wake_alarm.ps1 -Mode Status
```

Replace the example text before installation. The offline voice must be an installed Indian female voice (en-IN); it does not silently substitute a US voice. The default Windows output is preserved. During playback only, the alarm unmutes and raises default output to at least 90%, then restores previous levels unless manually changed. Check the selected output is audible before relying on it.

The user must remain signed in (locking is fine). Wake timers, firmware, Modern Standby and battery policies can delay or prevent waking; task registration alone is not a successful sleep test. This is not a powered-off or signed-out alarm. Use a separate dependable alarm until sleep/wake timing has been verified on the destination PC. Exact wake timing must be verified on the destination laptop before relying on this alarm.

To stop this separate daily alarm, run ` .\tools\setup_wake_alarm.ps1 -Mode Disable`. In-app reminder cancellation and app uninstall do not manage this separately installed task. `-Mode RemoveTest` removes only the owned one-shot test task. Personal alarm text, configuration and logs live under the user's `.sweety/alarms` directory and are not included in the source ZIP.

## Install on another computer

1. Copy/download `Sweety-Setup.exe` and run it. Keep the supplied SHA-256 file if you want to verify the transfer.
2. Select Full or the smaller installed-footprint Gemini option, then choose Desktop/startup/wake options. The Microsoft-signed Visual C++ prerequisite is included and requests Windows administrator approval only if the required runtime is missing/outdated.
3. Open Sweety and check microphone input/privacy permissions and a Windows speech-recognition language. Start with `Hey Sweety`, then `Downloads kholo`.
4. Offline commands/conversation can use the bundled models. For Gemini Live, enter your own API key in Settings, enable Live after wake, and Save. Internet/provider quotas apply.
5. Configure app mappings, contacts/integrations and Work routine for this computer. Chrome/WhatsApp/Office and their accounts are separate prerequisites for their corresponding features.

The creator's settings, API key, chats, contacts, routines, voice enrollment and browser sessions are not included. Fresh profiles use default permission checks. An existing profile is preserved. The default application location is the current user's LocalAppData Programs folder; personal data remains in the user's separate Sweety profile and documents workspace.

The installer is currently unsigned. Managed Windows policies may require publisher approval. It is not a Windows 7/8, 32-bit or ARM-native package. Full offline AI needs sufficient memory and disk space; 8 GB RAM or more is recommended. Actual microphone/app/hardware compatibility requires testing on the destination computer.

## Uninstall or update

Quit Sweety completely before installing an update or uninstalling. Use Windows Installed apps to uninstall. Uninstall removes installer-owned application/model files and shortcuts, while preserving personal profiles and documents. Microsoft shared runtimes are not uninstalled. Updating uses the same application identity and preserves settings.

## Build reproducibly

Install the [official Inno Setup 7 compiler](https://jrsoftware.org/inno-setup/downloads), respecting its license, and download the [official Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) to `.tools/VC_redist.x64.exe`. The builder verifies its Microsoft Authenticode signature. Speech and conversation runtimes must already be present under the existing Windows release directory, including their manifests/licenses.

```powershell
.\build-installer.ps1
```

The builder creates an explicitly selected, hashed payload in `build/installer-payload`, verifies model checksums against their pinned manifests, rejects personal/generated data files, and compiles `installer/Sweety.iss`. Outputs are `dist/Sweety-Setup.exe`, `Sweety-Setup.sha256` and `Sweety-Setup.json`. The output includes no installed-user profile. Generated staging is owned by the builder and must not contain user documents.

Use `-SkipAppBuild` only when `build/packaged-windows/Sweety-Assistant` is fresh. `-ReuseStaging` revalidates every staged file before recompiling a script-only change.

Music commands: the wake recognizer remains armed while other apps play audio. Listening leaves the Windows volume mixer unchanged by default. The optional Settings checkbox Lower other media volume while listening enables temporary lowering to at most 8%, restoring the prior level when capture/Live ends unless manually changed. System sounds, inactive sessions, Sweety and its helper processes are excluded. The microphone is never muted by this feature. Say `gana band karo` for a verified, idempotent media-session pause and `gana chalu karo` to resume. A compatible Windows media session is required. `ad skip kar do` uses an available enabled Skip ad button in the current Sweety Chrome tab, or Chrome accessibility when no managed browser is running. It does not open another browser, skip a track, or bypass unskippable ads. Loud speakers/external music and microphone quality can still affect wake recognition. Controlled Windows/Chrome checks can be run with `python tools/test_music_windows.py`; a real user mic wake test is separate.

Say `Sweety stop` or `ruk jao` to pause the assistant, cancel pending work and hide the mic popup. A separate local Windows constrained stop recognizer runs during active conversations/capture, including while reply audio is playing, independently of the cloud microphone gate. A completed Live stop transcript also stops locally without a model tool or approval. Wake listening remains armed if enabled; `Hey Sweety` resumes for a new command. Completed external actions cannot be undone. The local stop recognizer requires the default Windows mic and an installed speech recognizer; if unavailable it retries and reports a Pause-button fallback. `tools/test_stop_native.py` exercises the real recognition engine with generated WAVs; this is separate from a human mic test.

The frozen app supports `--initialize-profile`, `--enable-wake` and `--profile-dir <path>` for bootstrap/isolated deployment checks. An existing settings file is never overwritten by profile initialization. A custom profile uses its own Workspace and does not load the normal user's saved Gemini key. These switches do not bypass the normal single-instance guard for an interactive session.

The bundled Python runtime targets Windows 10 or newer, as documented by [Python](https://docs.python.org/3.14/using/windows.html). Large single EXEs are supported by the current [Inno Setup compiler](https://jrsoftware.org/files/is6-whatsnew.htm). If the result exceeds 2 GiB, [GitHub's individual release-asset limit](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) requires a different distribution host or a separate compact release; the source ZIP remains small.

Chrome tab commands: say `Chrome ka tab band karo`, `tab 2 band kar do`, or `YouTube wala tab band karo`. Existing normal Chrome and Sweety Chrome use the native tab strip. Tab numbers follow the current strip order. A duplicate title requires a tab number; a missing or ambiguous Chrome window does not open another browser. Closing invokes the exact tab's Close control and verifies its removal; it never substitutes application close or a blind keyboard shortcut. Unsaved-page dialogs are left for the user. The last tab closes its own Chrome window. `python tools/test_chrome_tabs_windows.py` verifies generated local tabs without touching existing user tabs.


Live microphone filtering uses local WebRTC VAD (mode 3) in 20 ms frames after band filtering and bounded level normalization. Confirmed speech frames are boosted; idle noise is suppressed. It is speech activity detection, not identity, liveness or anti-replay verification. Recorded speech, TV dialogue and singing may still be classified as speech. Generated local speech/noise QA: python tools/test_speech_gate_windows.py. Frozen --self-check verifies the native speech detector without recording.

