<p align="center"><img src="docs/assets/sweety-banner.svg" alt="Sweety - A voice-first assistant for Windows" width="100%"></p>

<p align="center"><strong>Speak in Hindi or Hinglish. Let Sweety help with everyday Windows tasks.</strong></p>
<p align="center">Windows 10/11 x64 · Python 3.14 · Local speech · Optional Gemini Live</p>
<p align="center"><img src="docs/assets/sweety-logo.png" alt="Sweety S microphone application logo" width="96"></p>
<p align="center"><a href="https://github.com/akshay7549/Sweety-Voice-Assistant/releases/latest">Download Windows app</a> · <a href="docs/QUICKSTART.md">Installation guide</a> · <a href="docs/FEATURES.md">Features</a> · <a href="docs/ARCHITECTURE.md">Architecture</a></p>

## Meet Sweety

**Version 1.0.2:** automatic recovery reads back uncertain app actions before continuing, regular Chrome tabs can be read, microphone readiness/noise handling and WhatsApp draft verification are improved, and a separate smaller Lite installer plus verified update downloads are available. Existing settings and accounts are preserved. See [validation and limits](docs/WINDOWS-ACCEPTANCE-102.md).

Sweety is a personal Windows voice assistant project by [Akshay Kumar](https://github.com/akshay7549). It brings Hindi/Hinglish conversation, a compact wake-word microphone toolbar, and supported desktop workflows into one application.

Say **Hey Sweety**, wait for the ready beep, then ask it to open an app, work with visible controls, search in Chrome, read a page, or manage a reminder. Local Whisper speech recognition and an optional local conversation model support offline use; Gemini Live adds cloud conversation when configured.

This repository contains the clean Windows source, tests, build scripts and guides. Ready-to-install application files are distributed through **Releases**.

## Download the application

Open [the latest release](https://github.com/akshay7549/Sweety-Voice-Assistant/releases/latest).

**Smaller download:** `Sweety-Setup-Lite.exe` is a standalone installer of about **299 MB**. It bundles Python and offline Hindi/English speech recognition. Gemini conversations need your own key and Internet; the large offline conversation model is excluded. Existing installed models are preserved when updating. [Updates and signing](docs/UPDATES-AND-SIGNING.md).

**Full offline edition:** download all three files into **the same folder**:

| File | Purpose |
| --- | --- |
| `Sweety-Setup.exe` | Run this installer |
| `Sweety-Setup-1.bin` | Required application/model data |
| `Sweety-Setup-2.bin` | Required application/model data |

Double-click **Sweety-Setup.exe**. Do not rename or open the BIN files. Total download is about **2.81 GB**. Python, offline Hindi/English speech recognition and the optional installed offline conversation model are bundled. Windows 10/11 Intel/AMD 64-bit is required; Windows 7/8, 32-bit and native ARM are not supported targets.

The installer is unsigned. Verify downloaded files against the release's `SHA256SUMS.txt`. The GitHub **Code → Download ZIP** button downloads source code, not the Windows application.

Follow the [Hindi/Hinglish quick-start guide](docs/QUICKSTART.md) for microphone, wake-word and optional Gemini configuration.

## What it can do

| Area | Implemented capabilities |
| --- | --- |
| Voice & conversation | Hey Sweety wake word, stop/pause, Hindi/Hinglish, local memory, optional Gemini Live, tentative mood cues |
| Windows apps | Launch/reuse supported app windows, inspect controls, perform bounded multi-step workflows and resume verified checkpoints |
| Screen & browser | Requested OCR/screenshots, native UI Automation controls, Chrome search/tab reading and supported form/media controls |
| Communication | Supported WhatsApp Desktop chat/draft/send/call controls; SMTP email drafts with CC and send |
| Files & productivity | Folder navigation, workspace file tools, reports/documents, reminder schedules and launch-only work routines |
| Personalization | Local preference profiles, configured app mappings and a compact microphone toolbar |

See the [feature and compatibility guide](docs/FEATURES.md) for prerequisites and limits. Installed app layouts, elevated windows, noisy audio and account/provider changes can affect automation. This is a desktop assistant project with defined tools, not a guarantee that every application action is supported.

## Try these commands

```text
Hey Sweety
Calculator kholo, 2 plus 3 karo aur result batao
Chrome kholo, Taj Mahal kab bana search karo aur Hindi mein batao
Downloads kholo
Screen dekho
Screenshot lo
Sweety stop
Hey Sweety
```

Commands that depend on specific apps, displayed controls or contacts require those apps and accounts to be configured first. After a recoverable app-workflow failure, say **app ka kaam jaari rakho**. Completed steps are skipped; uncertain clicks are not repeated blindly.

## Run from source

Install Python **3.14** with Tkinter and the Python launcher. In PowerShell:

```powershell
git clone https://github.com/akshay7549/Sweety-Voice-Assistant.git
cd Sweety-Voice-Assistant
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup-windows.ps1
.\.venv\Scripts\python.exe tools\setup_offline_speech.py
# Optional: download the local conversation model/runtime
.\.venv\Scripts\python.exe tools\setup_conversation.py
.\Start-Sweety.cmd
```

Setup requires internet access and installs the pinned dependencies. Models and vendor runtimes are downloaded separately for source development. See [development and build instructions](docs/DEVELOPMENT.md).

## How it works

```mermaid
flowchart LR
    A[Microphone and wake listener] --> B[Speech and conversation]
    B --> C[Command and task planner]
    C --> D[Permissions and task state]
    D --> E[Windows and Chrome tools]
    E --> F[Observe and verify result]
    F --> B
    B <--> G[Local memory and preferences]
    B <--> H[Optional Gemini Live]
```

[Architecture notes](docs/ARCHITECTURE.md) explain the modules and checkpoint behavior.

## Validation and current limits

The Windows release baseline passed **269 regression tests**, frozen dependency/offline-runtime checks and a generated local Chrome form test. Tests use temporary storage and mocks where external services are involved. They do not certify every third-party app or a new laptop's microphone.

Owner-voice similarity is experimental, not verified biometric authentication. Recordings, music and other speech can still trigger recognition. Mood cues are tentative and are not a diagnosis. Exact wake-from-sleep alarm timing remains unverified. See [testing notes](docs/TESTING.md).

## Privacy and project notes

Personal keys, chats, contacts, user profiles, audio recordings, browser sessions, downloaded models and development environments are excluded from this repository. API keys should be entered only in local app Settings. Gemini Live sends its configured microphone/transcript data and explicitly requested cloud screen content to Google; local tools have separate data paths. See [privacy notes](docs/PRIVACY.md).

Dependencies retain their own licenses; see [dependency references](docs/DEPENDENCIES.md) and [third-party notices](installer/THIRD-PARTY-NOTICES.txt). No project-wide open-source license has been selected. This is an independent implementation and is not affiliated with other assistant brands.
