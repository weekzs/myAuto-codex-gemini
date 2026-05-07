"""
Machine ID generation module.
Derives a stable, hardware-based machine identifier on Windows.

The generated ID is cached to a local file on first run to prevent
instability caused by intermittent wmic query failures.
"""

import hashlib
import platform
import subprocess
import uuid
from pathlib import Path


# Cache file location: data/machine_id.cache (next to config.json)
_CACHE_FILE = Path(__file__).parent.parent.parent / "data" / "machine_id.cache"


def _generate_machine_id() -> str:
    """
    Generate a fresh SHA-256 hex digest from hardware identifiers.

    On Windows: uses CPU ProcessorId, BIOS SerialNumber, Baseboard SerialNumber
    via 'wmic' commands.

    Fallback: uses uuid.getnode() (MAC address) + platform.node() if wmic fails.
    """
    parts = []

    if platform.system() == "Windows":
        wmic_queries = [
            ("cpu", "get ProcessorId"),
            ("bios", "get SerialNumber"),
            ("baseboard", "get SerialNumber"),
        ]
        for component, query in wmic_queries:
            try:
                result = subprocess.run(
                    ["wmic", component, query],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                )
                lines = [
                    line.strip()
                    for line in result.stdout.strip().splitlines()
                    if line.strip()
                    and line.strip().lower() != query.split()[-1].lower()
                ]
                if lines:
                    parts.append(lines[0])
            except Exception:
                pass

    # Fallback if nothing was collected (non-Windows or wmic failure)
    if not parts:
        parts.append(str(uuid.getnode()))
        parts.append(platform.node())

    combined = " ".join(parts)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def get_machine_id() -> str:
    """
    Return a stable machine ID string (SHA-256 hex, 64 chars).

    On first call the ID is generated from hardware and persisted to
    a local cache file.  Subsequent calls always read from the cache
    so the ID stays stable even if wmic returns inconsistent results
    (which happens frequently on newer Windows versions).

    The cache is only regenerated when it doesn't exist or is corrupted.
    """
    # 1. Try reading from cache — always trust it if valid
    try:
        if _CACHE_FILE.exists():
            cached = _CACHE_FILE.read_text(encoding="utf-8").strip()
            if len(cached) == 64:
                return cached
    except Exception:
        pass

    # 2. No valid cache — generate fresh ID and persist
    fresh_id = _generate_machine_id()
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(fresh_id, encoding="utf-8")
    except Exception:
        pass

    return fresh_id
