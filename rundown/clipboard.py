"""Windows clipboard helper (pyperclip primary, PowerShell fallback)."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path


def copy_text(text: str) -> bool:
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception:  # noqa: BLE001 - fall through to PowerShell
        pass

    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(text)
            tmp = f.name
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Set-Clipboard -Value (Get-Content -Raw -Encoding UTF8 '{tmp}')",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        Path(tmp).unlink(missing_ok=True)
        return True
    except Exception:  # noqa: BLE001
        return False
