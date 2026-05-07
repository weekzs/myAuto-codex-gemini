# Project Status

Generated: 2026-03-26
Current version: `v6.4.1`

## Current State

LingYi Notes is a PyQt6 desktop application for generating AI notes from Bilibili videos, local subtitles, and local videos.

Stable, shipping capabilities:

- Bilibili single video, smart scope, full playlist, and custom episode selection
- Local subtitle batch processing
- Local video batch processing
- Plain-text notes and image notes
- Long-content chunking, continuation, and auto optimization
- Offline activation and packaged Windows release

## Recent Completed Work

### UI and UX

- compacted the settings dialog layout
- removed large info panels from settings tabs
- moved many explanations to tooltips
- kept math / solution-step note generation as a configurable option

### Combobox Stability

- added explicit SVG arrows for key comboboxes
- applied safe popup font handling to settings dialog comboboxes
- applied the same combobox fix to the main window download-scope selector

### Packaging and Cleanup

- aligned docs with the current PyQt6-only project shape
- refreshed the EXE build script defaults and release notes
- removed temporary patch scripts and obvious generated clutter from the source tree

## Active Code Layout

```text
src/
├── asr/
├── config/
├── downloader/
├── gui_pyqt/
├── licensing/
├── screenshot/
├── security/
├── summarizer/
└── utils/
```

## Current Risks / Follow-ups

- further verify combobox font warnings across every remaining dialog and popup
- add more regression coverage for packaging and UI startup flows
- continue pruning outdated documentation that still references older GUI stacks

## Recommended Next Steps

1. run a fresh packaged build with `build_exe.bat`
2. smoke-test dropdowns in packaged and source runs
3. review `docs/archive/` and move or delete any outdated files no longer worth keeping

Last updated: 2026-03-26
