"""Tesseract-OCR über die Kommandozeile (lokal, ohne Netzwerk, ohne zusätzliche Python-Pakete)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

_WIN_PATHS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


class OcrUnavailableError(RuntimeError):
    """Tesseract wurde nicht gefunden."""


class OcrError(RuntimeError):
    """Tesseract meldete einen Fehler für ein Bild."""


def _candidates() -> Iterator[str]:
    env = os.environ.get("TAXDOCS_TESSERACT")
    if env:
        yield env
    # Portables Paket: runtime/tesseract neben src/
    for base in (Path(__file__).resolve().parents[3], Path.cwd()):
        yield str(base / "runtime" / "tesseract" / "tesseract.exe")
        yield str(base / "runtime" / "tesseract" / "tesseract")
    found = shutil.which("tesseract")
    if found:
        yield found
    if os.name == "nt":
        yield from _WIN_PATHS


@lru_cache(maxsize=1)
def find_tesseract() -> str | None:
    for cand in _candidates():
        if cand and os.path.isfile(cand):
            return cand
    return None


def _env_for(exe: str) -> dict[str, str]:
    env = dict(os.environ)
    tessdata = Path(exe).parent / "tessdata"
    if "TESSDATA_PREFIX" not in env and tessdata.is_dir():
        env["TESSDATA_PREFIX"] = str(tessdata)
    return env


def _run(args: list[str], exe: str, timeout: int) -> subprocess.CompletedProcess[bytes]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    return subprocess.run(args, capture_output=True, timeout=timeout, env=_env_for(exe),
                          creationflags=flags, check=False)


@lru_cache(maxsize=4)
def available_languages(exe: str) -> frozenset[str]:
    try:
        out = _run([exe, "--list-langs"], exe, 30).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return frozenset()
    langs = [ln.strip() for ln in out.splitlines()[1:] if ln.strip()]
    return frozenset(langs)


def pick_language(preferred: str, available: frozenset[str] | set[str]) -> str:
    """Wählt aus ``deu+eng`` die installierten Sprachen; sonst deu, eng oder die erste vorhandene."""
    wanted = [part for part in preferred.split("+") if part in available]
    if wanted:
        return "+".join(wanted)
    for fallback in ("deu", "eng"):
        if fallback in available:
            return fallback
    usable = sorted(a for a in available if a != "osd")
    return usable[0] if usable else ""


def status() -> dict[str, object]:
    """Für die Oberfläche: Pfad und Sprachen von Tesseract (oder ``None``)."""
    exe = find_tesseract()
    return {"exe": exe, "languages": sorted(available_languages(exe)) if exe else []}


def ocr_png(png: bytes, lang: str, tmp_dir: Path, timeout: int = 180) -> str:
    """Erkennt Text in einem PNG. Zwischendatei liegt nur kurz im kontrollierten Temp-Ordner."""
    exe = find_tesseract()
    if not exe:
        raise OcrUnavailableError("Tesseract wurde nicht gefunden.")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".png", prefix="ocr_", dir=str(tmp_dir))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(png)
        args = [exe, name, "stdout", "--psm", "3"]
        if lang:
            args += ["-l", lang]
        try:
            res = _run(args, exe, timeout)
        except subprocess.TimeoutExpired as exc:
            raise OcrError("Zeitüberschreitung bei der Texterkennung") from exc
        if res.returncode != 0:
            # Fehlertext von Tesseract enthält keine Dokumentinhalte, nur Programmmeldungen.
            msg = res.stderr.decode("utf-8", "replace").strip().splitlines()
            raise OcrError(f"Tesseract-Fehler {res.returncode}: {msg[-1][:200] if msg else ''}")
        return res.stdout.decode("utf-8", "replace")
    finally:
        try:
            os.remove(name)
        except OSError:
            pass


def clean_tmp(tmp_dir: Path) -> None:
    """Entfernt übrig gebliebene OCR-Zwischendateien (z. B. nach einem Abbruch)."""
    if not tmp_dir.is_dir():
        return
    for f in tmp_dir.glob("ocr_*.png"):
        try:
            f.unlink()
        except OSError:
            pass
