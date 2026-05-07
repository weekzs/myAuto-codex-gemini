# LingYi Notes

> PyQt6 desktop app for turning Bilibili videos, subtitle files, and local videos into structured AI study notes.

## Overview

LingYi Notes is now a single PyQt6 desktop application focused on video-to-notes workflows.

- Bilibili single video, smart scope, full playlist, and custom episode selection
- Local subtitle batch processing
- Local video batch processing with ASR
- Plain-text notes and image notes with screenshots
- Site-specific manual Cookie auth for YouTube and Bilibili
- Long-content chunking, continuation, and auto optimization
- Offline license activation and packaged Windows release

## Tech Stack

- Python 3.10+
- PyQt6
- OpenAI-compatible APIs, defaulting to DeepSeek-compatible endpoints
- yt-dlp + ffmpeg
- Local config and file-based outputs

## Quick Start

### 1. Create the environment

```bash
conda create -n myAuto python=3.10
conda activate myAuto
pip install -r requirements.txt
```

### 2. Make sure `ffmpeg.exe` is available

Place `ffmpeg.exe` in the project root, or configure its path in the app settings after startup.

### 3. Run the app

```bash
python main_pyqt.py
```

Windows launcher:

```bat
start.bat
```

## Packaging

Build the Windows release with:

```bat
build_exe.bat
```

Optional version override:

```bat
build_exe.bat 6.4.1
```

Outputs:

- `dist\LingYiNotes\`
- `dist\LingYiNotes_vVERSION_TIMESTAMP.zip`

## Main Features

### Input Modes

- `在线链接`: download and summarize from Bilibili or YouTube URLs
- `本地字幕`: summarize existing `.srt`, `.txt`, or `.vtt` files
- `本地视频`: transcribe local videos first, then summarize

### Processing Scope

- `仅当前单集`: only the current video
- `智能识别`: use current logic to decide single video vs playlist
- `全部分集`: process the full playlist
- `自定义选集`: probe the playlist and manually choose episodes

### Note Controls

- Simple vs detailed note mode
- Preset note styles
- Extra custom instructions
- Optional solution-step output for math/problem-solving videos
- Optional image-note mode with screenshots

### Download Auth

- Manual Cookie setup from `Settings -> 下载认证`
- Site dropdown for `YouTube` and `B站`
- Cookie is sent only to the matching site domain

### Long Content Strategy

- Auto chunking for long subtitles/transcripts
- Auto continuation when output looks truncated
- Optional chunk summary retention
- Auto token budgeting for safer generation

## Project Layout

```text
myAuto/
├── main_pyqt.py
├── start.bat
├── build_exe.bat
├── build_exe.spec
├── requirements.txt
├── src/
│   ├── asr/
│   ├── config/
│   ├── downloader/
│   ├── gui_pyqt/
│   ├── licensing/
│   ├── screenshot/
│   ├── security/
│   ├── summarizer/
│   └── utils/
├── docs/
├── tests/
└── tools/
```

## Settings UI Notes

Recent UI updates include:

- more compact settings dialog layout
- form-style rows for API, paths, and advanced options
- tooltip-based explanations instead of large hint blocks
- SVG-backed combobox arrows and explicit popup font handling for more stable dropdown rendering on Windows

## Troubleshooting

### App fails to start

- confirm `conda activate myAuto`
- confirm `python -c "import PyQt6"`
- confirm `python -c "import openai, yt_dlp"`

### Build fails

- confirm `pyinstaller` is installed in the active env
- confirm `ffmpeg.exe` exists in the project root
- confirm `build_exe.spec` still matches your conda environment path

### API connection fails

- verify API key in the settings dialog
- verify API base URL, for example `https://api.deepseek.com`
- test the connection from the settings dialog directly

### YouTube or Bilibili requires login

- open `Settings -> 下载认证`
- choose `YouTube` or `B站` from the site dropdown
- paste the complete browser `Request Headers -> Cookie`
- see `docs/COOKIE_AUTH_GUIDE.md` for the screenshot guide

## Docs

- `docs/README.md`
- `docs/COOKIE_AUTH_GUIDE.md`
- `docs/PROJECT_STATUS.md`
- `docs/CHANGELOG.md`
- `docs/ARCHITECTURE.md`

## License

This repository contains the app source and internal tooling. Treat `.env`, license-related material, and packaged builds as local-only assets unless intentionally releasing them.
