# Dependencies and official references

Dependencies retain their own licenses; this project does not replace/relicense them.

- Python and Tk: https://www.python.org/downloads/windows/
- cryptography: https://cryptography.io/en/latest/faq/#license
- PyInstaller packaging: https://pyinstaller.org/en/stable/license.html
- Android SDK/terms: https://developer.android.com/studio/terms
- Android Gradle plugin 8.7.3: https://developer.android.com/build/releases/agp-8-7-0-release-notes
- Gradle 8.9: https://gradle.org/releases/ and https://github.com/gradle/gradle/blob/master/LICENSE
- Android speech: https://developer.android.com/reference/android/speech/SpeechRecognizer
- Android default voice: https://developer.android.com/reference/android/speech/tts/TextToSpeech
- Android screen controls: https://developer.android.com/reference/android/accessibilityservice/AccessibilityService
- Notifications: https://developer.android.com/reference/android/service/notification/NotificationListenerService
- Windows speech: https://learn.microsoft.com/en-us/dotnet/api/system.speech.recognition.speechrecognitionengine
- Local command ASR: whisper.cpp official CPU build b5454, https://github.com/ggml-org/whisper.cpp/releases/tag/b5454 ; multilingual ggml-base.bin from https://huggingface.co/ggerganov/whisper.cpp . Downloaded archive and model are SHA-256 verified; exact sources/hashes are in runtime/speech/manifest.json (and the packaged speech directory). Their MIT licenses are included there.
- Microphone PCM input: sounddevice 0.5.6 / PortAudio, https://python-sounddevice.readthedocs.io/en/latest/api/raw-streams.html . RawInputStream uses buffers and does not need NumPy. The Windows wheel supplies PortAudio binaries and licensing metadata.
- Local conversation/planning: official llama.cpp CPU runtime b12074, https://github.com/ggml-org/llama.cpp/releases/tag/b12074 ; Qwen3-4B Q4_K_M from https://huggingface.co/Qwen/Qwen3-4B-GGUF . SHA-256 verified; exact pinned URLs/hashes and MIT/Apache licenses are included in runtime/brain and the packaged brain directory. A ChatML content template avoids the runtime's model-specific peg-native response parser incompatibility during multi-turn JSON replies.
- Persistent conversation storage uses Python's built-in sqlite3 module. No cloud memory/database is configured.
- Windows Desktop accessibility uses the built-in .NET Framework UI Automation libraries (UIAutomationClient, UIAutomationTypes, WindowsBase). The WhatsApp helper compiles locally with PowerShell Add-Type; no separate paid messaging SDK is used.
- Background lifecycle uses native Win32 notification-area APIs and a per-user Startup shortcut. No separate tray library or background Windows service is required. Optional current-user startup and wake-alarm tasks are described in INSTALL-WINDOWS.md. References: https://learn.microsoft.com/en-us/windows/win32/shell/notification-area and https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-createmutexw
- WhatsApp draft/link reference: https://faq.whatsapp.com/5913398998672934 ; Desktop sending UI behavior is not a stable public API and remains version dependent.
- Optional Gemini API/pricing: https://ai.google.dev/gemini-api/docs/pricing

SDK/Gradle caches and virtual environments are excluded from release/source ZIPs. Keep the Windows EXE's `_internal` folder, including package metadata/license files, with the executable. Speech engines and optional cloud AI have their own data/usage terms. No paid API call is needed for the supplied offline commands.

Local speech activity detection: webrtcvad-wheels 2.0.14.post1 (MIT, includes WebRTC licensing), https://github.com/daanzu/py-webrtcvad-wheels . The frozen distribution includes its native extension and metadata/licenses. Classification is local and never uploads audio.


App-control workflows use the installed Windows UIAutomationCore COM interfaces via comtypes. UIAutomationClient type-library bindings are bundled in the frozen build and generated locally on fresh source setups. Native control workers are isolated, have bounded preparation/response times and never substitute blind keyboard/mouse input.
