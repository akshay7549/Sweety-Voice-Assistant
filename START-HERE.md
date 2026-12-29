# Sweety Windows 1.0.3.3 — clean editable source

Yeh Windows 10/11, Intel/AMD x64 ke liye source project hai. Installer nahi hai.
ZIP extract karke kisi naye folder, jaise C:\Projects\Sweety, mein kaam karein.
Python 3.14 x64 (Tkinter aur Python launcher ke saath) install hona chahiye.
Initial dependency/model downloads ke liye internet chahiye.

## Run

Extracted folder mein PowerShell kholkar:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup-windows.ps1
.\.venv\Scripts\python.exe tools\setup_offline_speech.py
.\Start-Sweety.cmd
```

Optional offline conversation/planning model (lagbhag 2.5 GB ka extra download):

```powershell
.\.venv\Scripts\python.exe tools\setup_conversation.py
```

Gemini Live use karna ho to apni API key app ke Settings mein enter karein.
Microphone access Windows Settings mein allow karein. Chrome/WhatsApp/VLC/
Notepad++ integrations ke liye sambandhit app locally installed honi chahiye.
Indian Windows fallback voice installed voice packs par depend karti hai;
Gemini Live ka original Kore voice configuration preserve hai.
Purani installed Sweety ko Quit karke source copy chalayein: do listeners na chalayein.
Source aur installed app same Windows user ke existing local profile ko use kar sakte hain.

## Test aur EXE build

```powershell
.\.venv\Scripts\python.exe tools\run_unit_checks.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-windows.ps1
```

Build output: dist/windows/Sweety-Assistant/. EXE ke saath poora _internal folder
aur required speech/brain runtimes transfer karein. EXE akela portable nahi hai.
Installer banane ke liye docs/DEVELOPMENT.md padhein (Inno Setup aur official
VC++ redistributable alag chahiye). Application aur installer version 1.0.3.3 hai.

## Is archive mein kya hai

- Editable Python code, native Windows helpers, logo/assets, regression tests.
- Locked Python dependencies, setup/build scripts, user/developer guides.
- Recovery provenance, verification notes aur per-file SHA-256 manifest.
- API key, personal settings, contacts, chats, audio, models, virtual environment,
  installed binaries aur Git history shamil nahi hain.

## Source origin aur limits

Original editable local source folder unavailable tha. Public v1.0.3 source se
shuru karke installed 1.0.3.3 ke local Python changes aur scripts/assets recover
kiye gaye hain. Yeh original untouched source backup nahi, documented recovered
source hai. docs/SOURCE-RECOVERY-1.0.3.3.md mein exact verification scope dekhein.
Windows version, drivers, installed apps, network aur provider availability se
behavior badal sakta hai. Universal compatibility ya bug-free guarantee nahi hai.
Is export ne installed app, aapki key/settings ya voice ko modify nahi kiya.
