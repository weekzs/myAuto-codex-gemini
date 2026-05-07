# LingYi Notes Docs

## Core Docs

- `ARCHITECTURE.md` - current PyQt6 architecture and module layout
- `PROJECT_STATUS.md` - current shipping status and active cleanup notes
- `CHANGELOG.md` - release history and recent fixes

## User-Facing Reference

- `../README.md` - setup, usage, packaging, troubleshooting
- `COOKIE_AUTH_GUIDE.md` - YouTube/B站 manual Cookie setup guide with screenshots
- `archive/USER_MANUAL.md` - older extended manual, kept for reference

## Archive

- `archive/AGENTS.md`
- `archive/ENV_CHECKLIST.md`

These archive files contain older implementation notes, including CustomTkinter-era references that are no longer the main runtime path.

## Current App Scope

The active codebase is a single PyQt6 desktop app centered on:

- Bilibili note generation
- local subtitle and local video processing
- image notes and long-content optimization
- offline license activation
- Windows EXE packaging

## Maintenance Notes

- Keep docs aligned with `main_pyqt.py`, `src/gui_pyqt/`, and `build_exe.bat`
- Prefer updating core docs instead of adding one-off root markdown files
- Move historical notes to `docs/archive/` instead of keeping them in the project root

Last updated: 2026-05-07
