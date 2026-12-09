# Sweety Assistant for Windows

Sweety is a Windows desktop voice assistant with Hindi and Hinglish conversation, local command parsing, and optional Gemini Live integration.

This source distribution targets Windows 10/11 and Python 3.14. It contains the Windows application, regression tests, source setup tools and EXE build script. Configure your own accounts and credentials in the app.

## Set up and run

Install Python 3.14 with Tkinter and the Python launcher. Extract the ZIP into a writable folder. Open PowerShell in the extracted `Sweety-Assistant` folder and run these commands.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup-windows.ps1
.\.venv\Scripts\python.exe tools\setup_offline_speech.py
.\Start-Sweety.cmd
```

Setup installs the pinned dependencies from `windows/requirements-lock.txt`. The speech setup downloads and checks the local speech runtime and Hindi/English model. Downloads require internet access and disk space.

For optional local conversation and planning, install the separate model runtime.

```powershell
.\.venv\Scripts\python.exe tools\setup_conversation.py
```

For Gemini Live conversation and requested cloud screen analysis, enter your own Gemini API key in Settings and select an available model for your account. Google receives microphone audio and the screen content requested through cloud tools. Provider quotas and billing depend on your account.

Choose your microphone, voice, wake-word settings and device permissions in the app. Enable wake listening for “Hey Sweety” or “Bolo Sweety”. Configure Windows sign-in startup from the app when desired.

Wake listening and active Live audio refresh after Windows unlock or sleep/resume using your current pause and wake settings.

## Desktop features

- Hindi/Hinglish command parsing, optional Gemini Live conversation, local conversation memory and a visual avatar.
- Empathy voice guidance, tentative native-audio AI feeling cues and local speech pace/energy measurements in Live mode.
- Google Chrome search, tab reading and supported browser controls.
- App launching, visible control inspection, OCR clicks, screenshots and supported app workflows.
- WhatsApp Desktop conversation lookup using open, recent and searched chats. Matching-name rows follow WhatsApp display order. Named drafts and a separate “bhej do” command support message submission.
- Supported voice/video call controls, SMTP email drafts with CC, file and document tools, reports, project generation, reminders and system controls.

Example commands use the displayed names in your own WhatsApp Desktop account.

```text
Hey Sweety
WhatsApp par Contact Name ki chat kholo
Contact Name ko hello likho
Bhej do
Screen dekho
Screenshot lo
```

Local keys, contacts, chat history, recordings, profiles, account sessions and downloaded models belong in local storage. Keep credentials out of source control. The supplied `.gitignore` covers common local data, build outputs and caches.

## Empathy voice and mood cues

Enable **Empathy voice + tentative mood cues** in Settings for the next Live session. The Live prompt asks for calm, practical support for expressed stress, gentler delivery for sadness or tiredness, and warm responses to good news. Hindi/Hinglish remains the default.

The panel distinguishes expressed-feeling cues from tentative AI estimates using the currently heard voice and conversation context. It also shows measured pace and voice-energy variation. Your words and corrections take priority. Energy and silence alone produce an unclear mood result. Numeric acoustic measurements remain in memory, and conversation text follows your conversation-memory setting. Mood reports use the existing Live connection and stay outside device execution and audio pausing.

The setup remains compatible with `gemini-3.8-live` by omitting the legacy `enable_affective_dialog` option, as described in the [Google Live API capabilities guide](https://aistudio.google.com/docs/live-api/capabilities). Real-user voice and emotional accuracy also require acceptance testing on the target laptop.

## Context, task progress and work routine

Say **Is file ko kholo** after selecting exactly one item in the foreground File Explorer, or while Sweety's verified local preview is focused. The controller reads the actual selected item and rechecks the Explorer window identity. It opens folders or the supported read-only file preview; it does not run selected executables, guess a filename from chat, or select an ambiguous set of files. **Pichle folder mein jao** returns through the session's verified folder history; **parent folder kholo** goes up one level. The current Explorer folder is observed for these explicit requests. This is session context, not a copy of Explorer's complete private navigation history.

The existing wake toolbar expands slightly during an active task to show a short stage label and progress bar. Completed or failed status clears after five seconds. Progress does not reopen a hidden toolbar or take keyboard focus. A new task prevents an older completion timer from clearing its progress.

Configure **Settings → Work routine — apps and folders** with up to eight launch-only steps, one per line, such as `app: chrome` and `folder: Downloads`. Preset buttons are available, and Clear removes the configuration. Say **Kaam shuru karo** to execute the saved list. Every app/folder is verified, duplicate entries are removed, existing app windows are reused, and permission checks are applied per step. Other browsers remain excluded by the Chrome-only policy. No routine runs automatically at sign-in. The clean source has no personal routine preselected.

If interrupted, say **Routine jaari rakho**. Completed steps are skipped; an app launch already requested but not verified is not repeated blindly. Changing routine settings invalidates its checkpoint. Pause cancels pending file/app/routine tasks. Restart clears routine/file session checkpoints; app-control workflows have the encrypted restart/resume behavior described below. Real recognition and installed app compatibility still require target-laptop testing.

## Corrections, combined file tasks, recovery and activity

Navigation corrections such as `Downloads nahi Documents kholo` or `Chrome nahi Notepad kholo` replace the old destination. The deterministic correction path applies to navigation; it does not rewrite dictated messages, send recipients or file-write payloads.

Say `Downloads kholo aur report.txt file dhundho aur dikhao`. The `find_and_show_file` tool opens and verifies the folder, searches that folder for the requested filename, and displays a local read-only preview. Text/Markdown/CSV/log/JSON, extractable PDF/DOCX text and common images are supported; executable files are never run. Exact direct-child filenames take precedence. Recursive searches are bounded by time, examined files and directories, skip links/junctions, and ask for clarification on ambiguous matches. Preview contents stay local; the tool returns the selected path and verification status, not document contents. The preview window is reused to avoid duplicates. Image-only PDFs and unsupported formats require another viewer.

Only safe read/navigation/preview steps receive one automatic retry. Failed file tasks keep an in-session checkpoint. Say `file ka kaam jaari rakho` to continue at the failed step; completed folder and search steps are skipped. Changed file contents invalidate the checkpoint. File checkpoints are not retained after quitting. Starting a new file/app workflow replaces the previous pending workflow. Pause cancels pending workflows. Messages, submissions and file writes are not blindly retried.

Windows app-control tasks support up to twelve observed steps in one pinned app window. Sweety reads controls before input, uses native UI Automation and legacy accessible controls, follows only same-process owned dialogs, and verifies the requested final label or editable-text digest. Minimized original windows can be restored without depending on keyboard focus. Other app windows and guessed coordinates are not used as a fallback.

Before each input and after each verified step, the task checkpoint is saved with current-user Windows DPAPI encryption in `app-workflow.dpapi`. Say **app ka kaam jaari rakho** to resume, including after quitting/restarting Sweety while the original app window remains open. No task resumes automatically at startup. Completed steps are skipped, changed control IDs are reread, and a lost field-write response is resolved by comparing the actual text digest. An uncertain click is never blindly repeated. A changed/completely closed app window or user-edited completed text stops continuation. Explicit Stop/Pause cancels the saved task. A new app workflow or file workflow replaces it. Unsupported controls and unresponsive providers can still require manual recovery.

Native laptop checks: `python tools/test_app_workflow_windows.py` runs Calculator 2+3 with a read-only failure after two steps, recreates the runner, restores the minimized original window and verifies 5 with each input once. `python tools/test_app_dialog_workflow_windows.py` uses a disposable local editor/dialog and verifies lost-response recovery without duplicate text, including saved-file content. Both accept `--worker-exe <absolute-path-to-Sweety-Assistant.exe>` to test the packaged native worker. They do not use personal files, messages or cloud services.

Open **Settings → Recent activity / resume interrupted task**, or right-click the voice toolbar and select **Recent activity**. The last 100 command/action snippets and completion/failure statuses are saved locally, with common credential forms redacted. Result bodies, file contents and raw audio are not logged. History can be disabled or cleared in that window. Conversation memory remains separate. `Activity dikhao` reads the last 20 entries; an explicit Live history request shares those command snippets with Gemini. Do not dictate passwords or keys as commands. The history window also offers **Resume pending task**.

## Open drives and folders

Say `C drive kholo`, `Downloads kholo`, `Desktop folder kholo`, `This PC kholo`, or `open folder D:\Projects`. `Taskbar se Downloads kholo` opens the same location in File Explorer. The dedicated `open_folder` tool resolves Windows known folders, including redirected Desktop/Documents/Downloads paths, then verifies Explorer's folder location and brings that Explorer window forward. Existing Explorer windows are reused, including repeated requests for the same path. `Drive kholo` opens This PC to show drives; a missing drive is never invented.

A bare folder name is matched only against the selected workspace and direct relative paths under Windows known folders. If multiple matches exist or no match is found, Sweety asks for the exact absolute local path. Existing local directories can be opened outside the editing workspace; this grants no file-write or delete access. UNC/network paths, URLs and files are not accepted by this folder tool. Protected Windows desktops and shell integration failures can prevent navigation or focus; success is reported only after location readback.

## Small microphone indicator, pause and task focus

Waking Sweety with **Hey Sweety** shows a compact 200×96 dark voice toolbar at the bottom center, twenty pixels above the Windows work-area edge. It has a central microphone, Settings gear, Help and Close. The mic and Close pause the conversation; Hey Sweety resumes it. Startup, manually starting Live, ordinary status updates and follow-up prompts do not open a hidden toolbar. The toolbar stays above other windows without taking keyboard focus. Right-click it for additional controls. Settings and the tray still provide the full controls.

Pause stops tasks, conversation and cloud audio while retaining the enabled local wake listener. Say **Hey Sweety** to resume into a new listening session. Previous pending actions and drafts are not resumed automatically. Disable wake listening or Quit Sweety to stop the wake microphone as well. The laptop must be awake and signed in.

**Device settings → App focus mode** is enabled by default. Input checks pin the exact selected window and process lifetime. If focus changes during an authorized task, Sweety tries to restore that verified window before input; it never follows the mouse to select a new target. Windows can still refuse focus for protected or elevated windows. Closed, replaced, ambiguous or unverifiable targets stop input. This is task focus, not Windows Do Not Disturb or a permanent keyboard/mouse lock.

## Personalization profiles

Open **Settings → Personalization profiles / taste preferences**. Create up to twelve named profiles, save and activate one, or delete its preferences. Each profile can hold reply language, answer length, music and food taste, interests, dislikes and favourite apps for suggestions. Values are limited to 160 characters per field. These local settings are separate from conversation history; clearing conversation memory does not delete profiles. Disable personalization in this window to stop using and sharing stored preference values.

Voice or text commands include `meri preference music hai old Hindi songs`, `mujhe jazz music pasand hai`, `jawab chhota rakho`, `meri preference food hai vegetarian`, `meri preferences batao`, and `profile badlo Work`. An existing field is replaced when corrected; `meri preference music hai clear` removes it. Named profiles must first be created in Settings. Hindi-script music/food statements and short/long answer requests are also recognized. Unsupported phrasing does not silently save a preference; use a supported command or the editor.

Live reads current preferences through its personalization tool for relevant recommendations. Local conversation receives the active profile as context. Live shares the active profile with Google; disabled preferences are omitted from future profile reads and fresh sessions. Previously sent preferences remain in the existing Live context; stop Live and start a fresh session after disabling or deleting a profile. Current requests override saved tastes. Preferences do not grant permissions, change Chrome routing, select contacts or trigger device actions. Mood estimates never become permanent taste facts. Voice understanding and recommendation quality require real-microphone/provider acceptance testing.

## Run regression tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s windows/tests -v
```

The tests use temporary storage and mocked external messaging, devices and cloud services. Real microphone recognition, installed app layouts, notifications, hardware controls and third-party account access also require testing on the target laptop. WhatsApp UI updates and protected Windows windows can affect automation. Voice-profile similarity is experimental and provides no secure biometric or Windows login capability.

## Downloadable Windows installer

The installer build includes the application and optional offline AI models, initializes only a fresh user's profile, and preserves existing personal settings. See [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md) for installation, prerequisites, privacy, uninstall and reproducible build instructions. The installer source and builder are included in this source archive; generated binaries and personal data are excluded.

## Build the Windows EXE

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-windows.ps1
```

The output is `dist/windows/Sweety-Assistant/Sweety-Assistant.exe`. Keep its complete output folder together. Downloaded speech and local conversation runtimes are copied when present. Quit an existing Sweety instance before replacing its installed files.

## Create a clean source ZIP

```powershell
.\.venv\Scripts\python.exe tools\package_project.py --github-windows
```

The output is `dist/Sweety-Windows-GitHub.zip`. Extract its contents into your GitHub repository to publish the source. An integrity manifest accompanies the files inside the archive. The packager selects source files explicitly, excludes local environments and generated data, anonymizes development contact examples, and checks for common credential and local-path patterns.

Dependencies retain their own licenses. See `docs/DEPENDENCIES.md` for the project's dependency references. This is an independent assistant implementation. Hardware and third-party application support require target-system acceptance testing.
