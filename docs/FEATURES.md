# Features and compatibility

| Feature | Behavior | Requirements and limits |
| --- | --- | --- |
| Feature controls | Individual/master feature switches in Features and voice commands such as WhatsApp calling band/chalu karo | Persisted locally; microphone blocked means voice input cannot enable itself |
| Installer permissions | Fresh optional access unchecked; upgrade keeps choices unless explicitly reviewed | Windows mic/camera privacy and account sign-in are separate user steps |
| Wake and pause | Local Hey Sweety wake listener, compact toolbar, stop/pause and restart into a new session | Signed-in, awake Windows session; compatible microphone/recognizer; noise can affect recognition |
| Speech | Local multilingual Whisper command capture | Download runtime/model for source builds; included in release |
| Conversation | Local conversation model or configured Gemini Live, Hindi/Hinglish default guidance | Local model consumes memory/storage; cloud mode requires key/network/provider quota |
| Memory/preferences | Local conversation store and named taste/preference profiles | Profile preferences may be shared when used in a configured cloud session |
| Empathy cues | Expressed-feeling guidance and tentative acoustic/context cues | Not reliable emotion measurement, identity verification or medical assessment |
| App workflows | Up to twelve observed steps in a pinned window, readback verification and encrypted checkpoints | UI Automation and supported control layouts; protected/elevated windows may block input |
| Resume | Explicit app-workflow resume can survive assistant restart while original app remains open | Changed/replaced windows or completed text invalidate continuation; uncertain clicks are not blindly repeated |
| Chrome | Search/read tabs, supported clicks/forms and media controls | Installed Chrome; logins/CAPTCHAs/DRM and site-specific behavior remain external constraints |
| WhatsApp Desktop | Existing/recent/searched chat lookup; named drafts, send and supported call controls | WhatsApp version/layout and UI accessibility; account configuration and real recipient verification required |
| Email | SMTP drafts, CC and send | User-provided SMTP configuration, credentials/account requirements |
| Screen | Requested OCR, screenshots, visible controls and optional cloud analysis | Desktop access and supported target; cloud screen analysis transmits requested content |
| Files/documents | Folder navigation, bounded workspace operations, read-only previews, document/report tools | Formats and permissions vary; arbitrary executable execution is not a file preview |
| Reminders | Persistent app reminder schedules, notifications and snooze | On-time app alerts require Windows awake and Sweety running |
| Separate native alarm | Optional current-user Task Scheduler wake alarm with Indian female voice, five repetitions and bounded missed-start catch-up | Automatic resume and five spoken repetitions confirmed on the development laptop; other hardware/firmware/power policies need their own test |
| System controls | Supported audio, brightness, process and device tools | Hardware and access level determine availability |

## Examples

```text
Hey Sweety
Calculator kholo, 2 plus 3 karo aur result batao
Downloads kholo
Screen dekho
Screenshot lo
app ka kaam jaari rakho
Sweety stop
```

The detailed [Windows behavior guide](GITHUB-WINDOWS.md) covers work routines, file context, personalization, history and individual tool boundaries. Validate an app on the destination laptop before relying on automation.
