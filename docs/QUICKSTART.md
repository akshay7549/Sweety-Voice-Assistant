# Sweety install aur use karne ki guide

## 1. Windows application download karein

[Latest Release](https://github.com/akshay7549/Sweety-Voice-Assistant/releases/latest) se **Sweety-Windows-Setup.zip** download karein. ZIP par right-click → **Extract All** karein. Extracted folder mein **Sweety-Setup-Lite.exe** double-click karein. ZIP mein setup, guide aur checksum ek saath hain; alag BIN file nahi chahiye.

Is version mein Python aur offline Hindi/English speech included hain; AI conversation ke liye apni Gemini key/Internet chahiye. Large offline conversation model is ZIP mein included nahi hai. Pehle se installed offline model update mein preserve hota hai.

Installer mein **Permissions / Aapki choice** page par required features select karein. Fresh install par optional access unchecked hai. Hey Sweety ke liye Microphone aur wake listening select karein; Windows sign-in ke baad automatic start ke liye background startup select karein. Apps/keyboard, files, screen, camera, WhatsApp, email, Chrome, system, notifications, AI, memory aur shell permissions ko apni zaroorat ke hisaab se allow karein. Camera AI analysis ko AI permission aur WhatsApp ko app-control permission bhi chahiye.

Upgrade par existing choices preserve hongi. Unhe badalne ke liye **Review / replace** select karke apni nayi complete permission list choose karein. API key, password aur account login installer mein nahi maanga jata. Windows mic/camera privacy alag se user allow karta hai. Missing Microsoft runtime ke liye Windows administrator approval aa sakta hai. Installer unsigned hai; `SHA256SUMS.txt` se hash verify kar sakte hain.

Purana Full offline 1.0.2 package usi older release ki matching teen files se install hota hai. Use naye Lite installer ke saath mix na karein.

## 2. Microphone aur output select karein

Windows Settings â†’ System â†’ Sound mein sahi **Input** microphone aur **Output** speaker choose karein. Privacy & security â†’ Microphone mein desktop apps ke liye microphone access allow karein. Sweety Settings mein wake listening enable karein; installed Windows speech-recognition language bhi required ho sakti hai.

## 3. Pehli voice command

Normal awaaz mein **Hey Sweety** bolein. Compact mic toolbar aayega. Ready beep ke baad **Calculator kholo, 2 plus 3 karo aur result batao** bolein. Calculator ki screen par result aur Sweety ka reply verify karein.

**Sweety stop** ya **ruk jao** conversation/task pause karta hai. Enabled wake listener background mein rehta hai. **Hey Sweety** se nayi listening session shuru hoti hai. Quit ya wake listening disable karne se wake microphone bhi band hota hai.

## 4. Optional Gemini Live

Apni Gemini API key Settings mein save karein, available model select karein aur Live-after-wake option enable karein. Internet aur provider quota/billing apply hote hain. Key ko GitHub issue, chat, screenshot ya source code mein na daalein. Local offline options ke liye cloud key required nahi hai.

## 5. Apne apps configure karein

Chrome, WhatsApp Desktop, Notepad++ aur VLC jaisi third-party apps separately installed honi chahiye. App mappings, permissions aur account login target laptop par configure karein. Communication actions ke liye recipient/content ko pehle verify karein. Features tab mein individual features on/off kar sakte hain. “WhatsApp calling band karo” aur “WhatsApp calling chalu karo” se calling switch bhi voice se badalta hai. Blocked feature automatic task approval se enable nahi hota.

## Common problems

| Problem | Check |
| --- | --- |
| Wake word nahi sun rahi | Default input mic, desktop microphone permission, wake setting, installed recognizer/language |
| Popup aaya par command miss hui | Ready beep ka wait karein; input meter aur room/playback volume check karein |
| Awaaz sunai nahi di | Windows output device aur per-app volume mixer check karein |
| Browser kaam nahi karta | Google Chrome install karein; tab/account/site layout compatibility check karein |
| App button inaccessible | Elevated/protected window aur UI Automation support check karein; exact error share karein |
| Setup BIN file maangta hai | Dono BIN files original names ke saath EXE ke same folder mein rakhein |
| Alarm sleep se late chala | Wake timing hardware/Windows policies par depend karti hai; reliable backup alarm use karein |

## Update ya uninstall

Sweety ko completely Quit karke update installer run karein. Windows Settings â†’ Apps â†’ Installed apps se uninstall karein. Personal profile aur documents alag store hote hain aur uninstall par preserve kiye jaate hain. Separately installed native alarm task ko uske helper se disable karein; in-app reminder cancellation us task ko manage nahi karti.
