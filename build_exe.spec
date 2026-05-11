# -*- mode: python ; coding: utf-8 -*-
"""
凌一开发 v6.0 PyInstaller 打包配置 (PyQt6 版本)
"""

import sys
import os

block_cipher = None

# Conda环境DLL路径
conda_env = r'D:\AppInstall\anconda\envs\myAuto'
conda_bin = os.path.join(conda_env, 'Library', 'bin')

a = Analysis(
    ['main_pyqt.py'],
    pathex=[],
    binaries=[
        ('ffmpeg.exe', '.'),
        (os.path.join(conda_bin, 'ffi-8.dll'), '.'),
        (os.path.join(conda_bin, 'libbz2.dll'), '.'),
        (os.path.join(conda_bin, 'libexpat.dll'), '.'),
        (os.path.join(conda_bin, 'liblzma.dll'), '.'),
        (os.path.join(conda_bin, 'sqlite3.dll'), '.'),
    ],
    datas=[
        ('src/gui_pyqt/styles', 'src/gui_pyqt/styles'),
        ('assets', 'assets'),
    ],
    hiddenimports=[
        'PyQt6',
        'PyQt6.QtWidgets',
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.sip',
        'openai',
        'yt_dlp',
        'requests',
        'dotenv',
        'PIL',
        'pyperclip',
        'cryptography',
        'keyring',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tools',
        'tests',
        'customtkinter',
        'tkinter',
        'tkinterdnd2',
        'tkhtmlview',
        'darkdetect',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LingYiNotes',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon='assets/app_icon.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LingYiNotes',
)
