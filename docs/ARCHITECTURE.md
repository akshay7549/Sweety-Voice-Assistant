# Architecture

Sweety combines local speech and desktop control with optional cloud conversation. Application entry: `windows/main.py`; main UI/lifecycle: `windows/max_assistant/app.py`.

```mermaid
flowchart TD
    Wake[Wake listener / compact toolbar] --> Audio[Speech capture and activity detection]
    Audio --> Understand[Local commands / conversation / optional Gemini Live]
    Understand --> Tasks[Task executor and permissions]
    Tasks --> Win[Windows app and screen tools]
    Tasks --> Web[Chrome workspace]
    Tasks --> Files[File and document tools]
    Tasks --> Connect[Configured communication tools]
    Win --> Check[Observe result and checkpoint]
    Web --> Check
    Files --> Check
    Check --> Understand
    Understand <--> Memory[Local conversation and preferences]
```

## Important modules

- `speech.py`: local Whisper command speech capture and recognition.
- `conversation.py`: local model runtime and conversation storage.
- `task_executor.py`: task execution, bounded workflows and state.
- `native_controls.py`: Windows UI Automation worker boundary.
- `browser_workspace.py`: Chrome workspace and supported browser operations.
- `diagnostics.py`: packaged dependency/runtime health checks.
- `first_run.py`: isolated fresh-profile initialization without overwriting an existing profile.

Inspect the detailed source for each integration; tools do not imply universal control of arbitrary third-party applications.

## Verify and resume

App workflows pin a target window and process lifetime, inspect controls before input and verify requested results. Checkpoints use current-user DPAPI encryption. Explicit continuation skips verified completed steps and rejects changed targets. A lost text-write response can be resolved by comparing the actual text digest; an uncertain click is not replayed blindly. Stop/Pause cancels pending work.

## Data boundaries

Source code, downloaded runtimes and user profiles are separate. Cloud conversation is optional and sends configured audio/transcripts; explicitly requested cloud screen tools send the requested content. Local storage and dependency paths are described in [PRIVACY.md](PRIVACY.md).
