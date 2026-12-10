# Windows updates, Lite setup and signing

Sweety 1.0.2 adds a separate `Sweety-Setup-Lite.exe`. It includes the application
and offline Hindi/English speech recognition, without the approximately 2.4 GB
offline conversation model. Gemini conversations need your own configured key
and an Internet connection. Offline application commands still work.

Build the application and Lite installer:

```powershell
.\build-installer.ps1 -Lite
```

The builder needs the verified speech runtime at its default runtime directory.
For a different existing runtime directory, build the app first and run:

```powershell
.\build-windows.ps1 -PackageOnly
.\.venv\Scripts\python.exe tools/build_installer.py --lite --runtimes "PATH-TO-VERIFIED-RUNTIMES"
```

Lite and Full use separate staging directories. Both preserve an existing user
profile. A Lite upgrade does not delete an already installed offline model.

EL Studio → Updates checks the official public GitHub repository. Automatic
checks run after startup at most once daily, can be turned off, and do not delay
the microphone. Downloads require an exact official release URL, expected size
and GitHub SHA-256 asset digest. Corrupt/incomplete downloads are discarded.
The downloaded installer does not run automatically. Quit Sweety, then open it.
Older multipart Full releases must be downloaded with all their data slices.

## Publisher signing

No certificate is bundled or generated. An unsigned build remains unsigned.
For an installed current-user code-signing certificate/private key, use the
Windows SDK SignTool with the supplied script:

```powershell
.\tools\sign_windows.ps1 -Files "build/packaged-windows/Sweety-Assistant/Sweety-Assistant.exe" -CertificateThumbprint "YOUR-40-CHARACTER-PUBLIC-THUMBPRINT" -SignTool "PATH-TO-SIGNTOOL.EXE"
# Rebuild/restage the installer after signing the application, then sign setup:
.\tools\sign_windows.ps1 -Files "dist/Sweety-Setup-Lite.exe" -CertificateThumbprint "YOUR-40-CHARACTER-PUBLIC-THUMBPRINT" -SignTool "PATH-TO-SIGNTOOL.EXE"
```

The script checks code-signing usage, validity, private-key availability, the
timestamp and Windows trust result, then refreshes installer checksum/metadata.
Service-backed signing requires the relevant service's own authorized client;
do not put its credentials, PFX files or passwords in the repository.

Reference: [Microsoft SignTool documentation](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool).

## Acceptance checks

`tools/run_unit_checks.py` runs regression tests with stack diagnostics.
`tools/acceptance_windows.py` exercises disposable native workflows, speech/noise
fixtures, Notepad++ saved-file verification and alarm configuration. An optional
`--whatsapp-contact` performs lookup only, without writing or calling.
`tools/test_whatsapp_authorized_windows.py` is different: its explicit
`--send-text` argument authorizes a real send and `--voice-call` a real call.
It must only be run with the owner's exact current instructions.

`tools/test_package_windows.py` uses a separate fresh profile and checks the
compiled native worker and local Chrome form. This is a same-machine check, not
a substitute for installing on a clean Windows device or VM.
