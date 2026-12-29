# Source recovery verification — 1.0.3.3

Base: public repository akshay7549/Sweety-Voice-Assistant, commit
98723e793245b4880b73ff96149b09a47db79af8 (v1.0.3).
Reference: locally installed Sweety-Assistant.exe, PE version 1.0.3.3.
EXE SHA-256: 8a2afa77191768f35d68c346372151a82883a62bef87f70be0df1086bc89438f.

Recovered changes cover app wake/live handoff, live network connection racing,
Windows wake evidence/candidate checking, optional transcription prompt, and
WhatsApp OCR avatar/name matching. Installed native scripts and assets are copied.

All 74 own Python modules have editable source. Compiled code comparison finds
74 complete module matches after excluding filenames/line tables and compiler
class-first-line metadata. Bytecode instructions, constants, names, exception
tables and nested functions match under that normalization. Native scripts and
assets are copied from the installed package. The upstream wake-stop unit test's
UI mock was updated for the existing 1.0.3.3 show_panel call.

This is behavioral reconstruction evidence, not a claim of byte-identical EXE
rebuilding. Original comments/formatting in reconstructed functions may differ.
No models or external application accounts are included. No fresh real-microphone,
cloud or end-to-end WhatsApp success is asserted by this source export.

Regression verification on this machine:

```text
Ran 310 tests in 86.814s
OK
```
