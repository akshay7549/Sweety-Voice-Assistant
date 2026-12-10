# Sweety install aur use karne ki guide

## 1. Windows application download karein

[Latest Release](https://github.com/akshay7549/Sweety-Voice-Assistant/releases/latest) kholein. Chhote standalone setup ke liye **`Sweety-Setup-Lite.exe`** download karein (lagbhag 299 MB). Ismein offline speech hai; AI conversation ke liye apni Gemini key/Internet chahiye. Bade offline AI model ko Lite mein include nahi kiya gaya hai.

Full offline edition ke liye `Sweety-Setup.exe`, `Sweety-Setup-1.bin` aur `Sweety-Setup-2.bin` teenon ko ek hi folder mein download karein. Naam na badlein. Total download lagbhag 2.81 GB hai. Full edition ki sirf chhoti launcher EXE se installation complete nahi hogi. Lite EXE alag standalone installer hai.

Apni edition ki Setup EXE double-click karein. Full installation mein offline conversation model bhi select kar sakte hain. Installer Python aur required runtime files bundle karta hai; Microsoft runtime ki zaroorat hone par Windows administrator approval maang sakta hai. Installer unsigned hai. Published SHA-256 hashes se files verify kar sakte hain.

## 2. Microphone aur output select karein

Windows Settings → System → Sound mein sahi **Input** microphone aur **Output** speaker choose karein. Privacy & security → Microphone mein desktop apps ke liye microphone access allow karein. Sweety Settings mein wake listening enable karein; installed Windows speech-recognition language bhi required ho sakti hai.

## 3. Pehli voice command

Normal awaaz mein **Hey Sweety** bolein. Compact mic toolbar aayega. Ready beep ke baad **Calculator kholo, 2 plus 3 karo aur result batao** bolein. Calculator ki screen par result aur Sweety ka reply verify karein.

**Sweety stop** ya **ruk jao** conversation/task pause karta hai. Enabled wake listener background mein rehta hai. **Hey Sweety** se nayi listening session shuru hoti hai. Quit ya wake listening disable karne se wake microphone bhi band hota hai.

## 4. Optional Gemini Live

Apni Gemini API key Settings mein save karein, available model select karein aur Live-after-wake option enable karein. Internet aur provider quota/billing apply hote hain. Key ko GitHub issue, chat, screenshot ya source code mein na daalein. Local offline options ke liye cloud key required nahi hai.

## 5. Apne apps configure karein

Chrome, WhatsApp Desktop, Notepad++ aur VLC jaisi third-party apps separately installed honi chahiye. App mappings, permissions aur account login target laptop par configure karein. Communication actions ke liye recipient/content ko pehle verify karein. Fresh profiles use default permission checks.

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

Sweety ko completely Quit karke update installer run karein. Windows Settings → Apps → Installed apps se uninstall karein. Personal profile aur documents alag store hote hain aur uninstall par preserve kiye jaate hain. Separately installed native alarm task ko uske helper se disable karein; in-app reminder cancellation us task ko manage nahi karti.
