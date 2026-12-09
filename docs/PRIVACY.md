# Privacy and clean-source notes

The published source excludes personal settings, API keys, contact lists, conversations, databases, recorded audio, browser sessions, model files, caches, virtual environments and build products. Development contact-name examples are replaced with generic sample names by the clean-source packager. A file-hash manifest accompanies the source.

Installed user data lives in a separate local Sweety profile/workspace. A transferred installer initializes a fresh profile and preserves an existing one. It does not transfer the creator's keys/accounts. Enter provider keys only through your local app Settings. Avoid sharing keys or sensitive file contents in issue reports or diagnostic screenshots.

Gemini Live is optional and uses Google services for configured microphone audio/transcripts and explicitly requested cloud screen analysis. Active preferences/history may be shared when their corresponding cloud tools are requested. Stop and start a fresh Live session after changing what should be shared. Provider quotas and account terms apply.

Local speech activity detection is not proof of human presence or owner identity. Recorded/synthetic speech and background dialogue may be recognized. The experimental voice profile is not secure biometric login or Windows unlock.

`SOURCE-MANIFEST.json` records paths, byte lengths and SHA-256 hashes. It excludes itself and the Git database. Release checksum files cover downloadable binaries separately.
