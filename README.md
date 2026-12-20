# ClipDoodle

ClipDoodle is an early Windows desktop replay-buffer recorder. It starts a rolling desktop capture automatically when the app opens and saves recent moments with a global hotkey.

## Features in the current source

- Automatic replay-buffer startup.
- Global save hotkey (default: Ctrl + Shift + F9).
- Configurable clip duration (5–600 seconds).
- Option to discard clips when the full requested history is unavailable.
- Persistent hotkey, duration, incomplete-clip preference, and save-folder settings.
- Manual stop control.
- Local MP4 output. The app does not upload recordings.

## Requirements

- Windows 10 or Windows 11.
- FFmpeg with the `gdigrab` desktop-capture input and `libx264` encoder.
- Python 3.10+ for development.

## Run from source

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
# Place ffmpeg.exe in the project root.
python main.py
```

## Build locally

```powershell
pyinstaller --noconfirm --clean --windowed --name ClipDoodle --onedir --add-binary "ffmpeg.exe;." main.py
```

Install Inno Setup 6, then compile `installer/ClipDoodle.iss` from the repository root after building with PyInstaller.

## GitHub release workflow

Push a version tag such as `v0.1.0`. The workflow in `.github/workflows/build-release.yml` builds the Windows application, downloads an FFmpeg essentials build for packaging, creates the installer, and attaches it to the GitHub Release.

## Current limitations

- This build captures desktop video only; it does not capture system or microphone audio.
- Stopping the buffer is currently a one-way action for that app session; reopen ClipDoodle to start a fresh buffer.
- The app does not yet perform in-app automatic update checks or silently install updates. Releases are published through GitHub Actions.
- The installer/release workflow still needs a successful tagged CI run and on-device testing before it should be treated as a production installer.
- FFmpeg is a separate project. Review the licence and notices for the exact FFmpeg build you redistribute.
