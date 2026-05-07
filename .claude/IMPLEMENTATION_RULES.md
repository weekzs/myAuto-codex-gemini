# LingYi Notes - Phase 1 Implementation Rules

## Project Context

**Project Name**: LingYi Notes (凌一开发)
**Current Version**: v5.0.1
**Target Version**: v6.0.0
**Development Phase**: Phase 1 - Security Hardening & Code Refactoring

## Conda Environment

**Environment Name**: `myAuto`
**Python Version**: 3.10.19
**Location**: `D:\AppInstall\anconda\envs\myAuto`

**Activation Command**:
```bash
conda activate myAuto
```

## Security Implementation Rules

### 1. API Key Management

**CRITICAL**: Never store API keys in plaintext
- Use `KeyManager` from `src/security/key_manager.py`
- Keys are encrypted using Fernet (symmetric encryption)
- Stored in system keyring (Windows Credential Manager)

**Usage**:
```python
from src.security.key_manager import KeyManager

km = KeyManager()
km.save_api_key("deepseek", "sk-xxx")
api_key = km.get_api_key("deepseek")
```

### 2. Input Validation

**ALWAYS validate user input** before processing
- Use `InputValidator` from `src/security/input_validator.py`
- Validate URLs, file paths, filenames, timestamps

**Usage**:
```python
from src.security.input_validator import InputValidator

# Validate Bilibili URL
if InputValidator.validate_bilibili_url(url):
    # Safe to process
    pass

# Sanitize filename
safe_name = InputValidator.sanitize_filename(user_input)

# Validate file path
if InputValidator.validate_file_path(path, ['.mp3', '.wav']):
    # Safe to read
    pass
```

### 3. Command Execution

**NEVER use shell=True or os.system()**
- Always use `subprocess.run()` with list arguments
- Parameterize all external commands

**Example**:
```python
import subprocess

# GOOD - Parameterized
cmd = ["ffmpeg", "-i", video_path, "-ss", timestamp, output_path]
subprocess.run(cmd, capture_output=True, timeout=30)

# BAD - Shell injection risk
os.system(f"ffmpeg -i {video_path} -ss {timestamp} {output_path}")
```

### 4. File Handling

**Prevent path traversal attacks**
- Validate all file paths
- Ensure paths are within project directory
- Sanitize filenames

**Example**:
```python
from pathlib import Path
from src.security.input_validator import InputValidator

# Validate path
if InputValidator.validate_file_path(user_path, must_exist=True):
    # Safe to use
    p = Path(user_path).resolve()
```

## Code Structure Rules

### Module Organization

```
src/
├── security/           # Security utilities
│   ├── key_manager.py
│   └── input_validator.py
├── gui/               # GUI components (to be refactored)
├── core/              # Business logic (Phase 2)
├── database/          # Database layer (Phase 2)
├── summarizer/        # AI summarization
├── asr/              # Speech recognition
├── downloader/       # Video/audio download
├── screenshot/       # Video screenshot
└── licensing/        # License management
```

### Naming Conventions

- **Classes**: PascalCase (e.g., `KeyManager`, `InputValidator`)
- **Functions**: snake_case (e.g., `save_api_key`, `validate_url`)
- **Constants**: UPPER_SNAKE_CASE (e.g., `SERVICE_NAME`, `ALLOWED_DOMAINS`)
- **Private methods**: prefix with `_` (e.g., `_get_cipher`)

### Documentation

**All public APIs must have docstrings**:
```python
def save_api_key(self, provider: str, api_key: str) -> bool:
    """
    Save API key securely.

    Args:
        provider: Provider name (e.g., "deepseek", "openai")
        api_key: The API key to save

    Returns:
        bool: True if saved successfully, False otherwise
    """
```

## Git Rules

### .gitignore

**MUST ignore**:
- `.env` files (contains API keys)
- `data/config.json` (user configuration)
- `data/audio/`, `data/video/`, `data/subtitles/` (cache directories)
- `*.key`, `secrets/` (security files)

### Commit Messages

Follow conventional commits:
```
feat: add KeyManager for secure API key storage
fix: prevent path traversal in file validation
refactor: split app.py into multiple modules
docs: update architecture documentation
test: add security module tests
```

## Testing Rules

### Test Files

- Place tests in project root or `tests/` directory
- Name test files with `test_` prefix (e.g., `test_security.py`)
- Use descriptive test function names

### Running Tests

```bash
# Activate environment
conda activate myAuto

# Run specific test
python test_security.py

# Run all tests (when pytest is configured)
pytest tests/
```

## Dependencies Management

### requirements.txt

**ALWAYS use fixed versions** (not `>=`):
```txt
# GOOD
openai==1.12.0
cryptography==42.0.5

# BAD
openai>=1.0.0
cryptography>=42.0.0
```

### Installing Dependencies

```bash
conda activate myAuto
pip install -r requirements.txt
```

## Phase 1 Checklist

### Week 1: Security Hardening ✅

- [x] Create `src/security/` module
- [x] Implement `KeyManager`
- [x] Implement `InputValidator`
- [x] Update `requirements.txt` with fixed versions
- [x] Update `.gitignore` for security
- [x] Create migration tool `migrate_api_keys.py`
- [x] Create test script `test_security.py`

### Week 2: GUI Refactoring (Next)

- [ ] Split `app.py` into modules
- [ ] Create view base class
- [ ] Implement sidebar view
- [ ] Implement editor view
- [ ] Implement outline view

### Week 3: Theme System & Logging

- [ ] Create theme configuration files
- [ ] Implement theme switching
- [ ] Optimize logging (filter sensitive data)
- [ ] Add log rotation

## Important Notes

### API Key Security

**CRITICAL**: The following API key was exposed in `.env`:
```
sk-c056ddb78e7e4260b8a2e59542eeba0e
```

**Action Required**:
1. Revoke this key from DeepSeek dashboard
2. Generate new API key
3. Use `migrate_api_keys.py` to store securely
4. Delete plaintext key from `.env`

### System Requirements

**KeyManager requires**:
- Windows: Windows Credential Manager (built-in)
- macOS: Keychain (built-in)
- Linux: Secret Service (install `gnome-keyring` or `kwallet`)

If keyring is unavailable, KeyManager will log a warning and fall back to plaintext storage.

## Quick Reference

### Activate Environment
```bash
conda activate myAuto
```

### Install Dependencies
```bash
pip install cryptography keyring
```

### Run Tests
```bash
python test_security.py
```

### Migrate API Keys
```bash
python migrate_api_keys.py
```

### Start Application
```bash
python main.py
```

---

**Last Updated**: 2026-03-09
**Document Version**: 1.0.0
