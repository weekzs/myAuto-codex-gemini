# Offline License System Skill

## Overview
A complete, secure, and offline license verification system for Python desktop applications. It uses HMAC-SHA256 to sign hardware-based machine IDs, ensuring licenses are locked to specific devices without requiring an internet connection.

## Features
- **Offline Verification**: No license server required.
- **Hardware Binding**: Licenses are locked to CPU/BIOS/Motherboard serials.
- **Secure**: HMAC-SHA256 signature prevents tampering.
- **Developer Tools**: GUI tool for generating licenses.
- **Safe Packaging**: Script to exclude private keys from user distributions.

---

## 1. Core Logic (Backend)

### Machine ID Generation
Extracts stable hardware identifiers to create a unique fingerprint.

```python
# src/utils/machine_id.py
import hashlib, platform, subprocess, uuid

def get_machine_id() -> str:
    parts = []
    if platform.system() == "Windows":
        # Execute wmic commands to get hardware serials
        # ... (implementation details)
        pass

    if not parts:
        parts.append(str(uuid.getnode()))

    return hashlib.sha256(" ".join(parts).encode()).hexdigest()
```

### License Validation
Verifies that the provided license code matches the current machine ID and signature.

```python
# src/licensing/license_manager.py
import hmac, hashlib

_SECRET_KEY = "YOUR-PRIVATE-SECRET-KEY" # Keep this safe!

def validate(license_code, machine_id):
    # Format: machine_id:product_id:signature
    mid, pid, sig = license_code.split(":")

    if mid != machine_id: return False

    expected_sig = hmac.new(
        _SECRET_KEY.encode(),
        f"{mid}:{pid}".encode(),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(sig, expected_sig)
```

---

## 2. Frontend Integration (GUI)

### Activation Dialog
A modern, centering, and draggable dialog using `customtkinter`.

**Key Features:**
- **Auto-centering**: Calculates screen center for perfect positioning.
- **Draggable**: Custom event bindings for mouse drag (fixes modal window issues).
- **Clipboard Support**: One-click copy for Machine ID.

```python
# src/gui/app.py (Snippet)
class ActivationDialog(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Activate Software")

        # Center Window
        ws = self.winfo_screenwidth()
        hs = self.winfo_screenheight()
        self.geometry(f"400x300+{int((ws/2)-200)}+{int((hs/2)-150)}")

        # Enable Dragging
        self.bind("<ButtonPress-1>", self.start_move)
        self.bind("<B1-Motion>", self.do_move)

        # UI Elements: Machine ID (ReadOnly Entry), Copy Button, Paste Input
```

---

## 3. Developer Tools

### License Generator GUI
A standalone tool for the developer to generate licenses.

- **Path**: `tools/license_generator_gui.py`
- **Function**: Accepts a Machine ID, signs it with the `SECRET_KEY`, and outputs the License Code.
- **Security**: This tool MUST NOT be distributed to end-users.

---

## 4. Packaging Strategy

### Secure Packaging Script (`package.bat`)
Ensures that developer tools and configuration files containing secrets are **excluded** from the public release.

```batch
@echo off
set DIST_DIR=dist\MyApp_v1.0

REM 1. Create Distribution Directory
mkdir "%DIST_DIR%"

REM 2. Copy ONLY runtime files
xcopy "src" "%DIST_DIR%\src" /s /e /i /y
xcopy "main.py" "%DIST_DIR%\" /y

REM 3. EXCLUDE tools and private keys
REM Do NOT copy "tools/" directory
REM Do NOT copy ".env" or "config.json" (force user to activate)

REM 4. Zip the result
powershell Compress-Archive -Path "%DIST_DIR%" -DestinationPath "Release.zip"
```

## Usage
1. Copy `src/utils/machine_id.py` and `src/licensing/license_manager.py` to your project.
2. Update `_SECRET_KEY` with your own strong random string.
3. Use `tools/license_generator_gui.py` internally to generate keys.
4. Use `package.bat` to build safe releases.
