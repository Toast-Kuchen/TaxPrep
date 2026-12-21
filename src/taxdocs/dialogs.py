"""Native Windows-Auswahldialoge über PowerShell (kein tkinter nötig, funktioniert in portablem Python)."""

from __future__ import annotations

import os
import subprocess

_FOLDER = r"""
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true}
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = 'Ordner auswählen'
if ($d.ShowDialog($o) -eq 'OK') { Write-Output $d.SelectedPath }
"""

_FILE = r"""
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true}
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Filter = 'MBOX-Dateien (*.mbox)|*.mbox|Alle Dateien (*.*)|*.*'
if ($d.ShowDialog($o) -eq 'OK') { Write-Output $d.FileName }
"""


def _run(script: str) -> str | None:
    if os.name != "nt":
        return None
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True,
                           text=True, encoding="utf-8", timeout=900, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    return out or None


def pick_folder() -> str | None:
    return _run(_FOLDER)


def pick_mbox_file() -> str | None:
    return _run(_FILE)
