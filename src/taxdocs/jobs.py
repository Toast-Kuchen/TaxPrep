"""Hintergrundaufträge (Scan, MBOX-Import, Textextraktion, Klassifizierung).

Es läuft immer höchstens ein Auftrag (SQLite hat nur einen Schreiber). Der Auftrag arbeitet in einem eigenen Thread
mit eigener Datenbankverbindung; die Oberfläche fragt Fortschritt ab und kann abbrechen. Ein Abbruch ist
kooperativ: der Lauf beendet das aktuelle Dokument und speichert alles bisher Erledigte.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config, db, ingest, nasfolders
from .classification import engine
from .extraction import pipeline


@dataclass
class Job:
    kind: str
    label: str
    status: str = "running"            # running | finished | cancelled | failed
    done: int = 0
    total: int = 0                     # 0 = unbekannt
    message: str = ""
    started: float = field(default_factory=time.time)
    finished: float | None = None
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


Worker = Callable[[sqlite3.Connection, Callable[[int, int, str], None], Callable[[], bool]], dict[str, Any]]


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._job: Job | None = None
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()

    # -- Abfrage
    def current(self) -> Job | None:
        with self._lock:
            return None if self._job is None else Job(**self._job.__dict__)

    def running(self) -> bool:
        with self._lock:
            return self._job is not None and self._job.status == "running"

    def cancel(self) -> None:
        self._cancel.set()

    def join(self, timeout: float = 60) -> bool:
        t = self._thread
        if t is not None:
            t.join(timeout)
            return not t.is_alive()
        return True

    def dismiss(self) -> None:
        """Blendet das Ergebnis des letzten Auftrags aus (nur wenn keiner läuft)."""
        with self._lock:
            if self._job is not None and self._job.status != "running":
                self._job = None

    # -- Start
    def start(self, kind: str, label: str, worker: Worker, db_file: str | Path | None = None) -> bool:
        """Startet einen Auftrag. Gibt ``False`` zurück, wenn bereits einer läuft."""
        with self._lock:
            if self._job is not None and self._job.status == "running":
                return False
            self._job = Job(kind=kind, label=label)
            self._cancel = threading.Event()
        path = Path(db_file) if db_file else config.db_path()
        cancel_event = self._cancel
        job = self._job

        def progress(done: int, total: int, message: str = "") -> None:
            with self._lock:
                job.done, job.total = done, total or job.total
                if message:
                    job.message = message

        def run() -> None:
            conn = db.open_database(path)
            conn.execute("PRAGMA busy_timeout = 30000")
            try:
                result = worker(conn, progress, cancel_event.is_set)
                with self._lock:
                    job.result = result
                    job.status = "cancelled" if cancel_event.is_set() or result.get("status") == "cancelled" \
                        else "finished"
            except BaseException as exc:  # noqa: BLE001 - jeder Fehler wird gemeldet, nie verschluckt
                with self._lock:
                    job.status = "failed"
                    job.error = f"{type(exc).__name__}: {str(exc)[:300]}"
            finally:
                with self._lock:
                    job.finished = time.time()
                conn.close()

        self._thread = threading.Thread(target=run, name=f"taxdocs-{kind}", daemon=True)
        self._thread.start()
        return True


manager = JobManager()


# ------------------------------------------------------------------ fertige Aufträge


def start_nas_scan(path: str, db_file: str | Path | None = None, folders: list[str] | None = None) -> bool:
    """Scannt das NAS. Mit ``folders`` (relative Ordnerpfade) nur die Dateien direkt in diesen Ordnern."""
    def worker(conn, progress, cancel):  # noqa: ANN001
        res = ingest.scan_nas(conn, path, progress=lambda _k, n: progress(n, 0, f"{n} Dateien geprüft"),
                              cancel=cancel, folders=folders)
        return {**res.__dict__, "kind": "nas"}

    label = "NAS-Scan" if folders is None else f"NAS-Scan ({len(folders)} Ordner)"
    return manager.start("nas", label, worker, db_file)


def start_folder_read(path: str, db_file: str | Path | None = None) -> bool:
    """Liest die Ordnerstruktur ein (nur Verzeichnislisting, keine Dateien)."""
    def worker(conn, progress, cancel):  # noqa: ANN001
        res = nasfolders.read_structure(conn, path, progress=progress, cancel=cancel)
        return {**res.__dict__, "kind": "folders"}

    return manager.start("folders", "Ordnerstruktur einlesen", worker, db_file)


def start_mbox_import(path: str, db_file: str | Path | None = None) -> bool:
    def worker(conn, progress, cancel):  # noqa: ANN001
        res = ingest.import_mbox(conn, path, config.attachments_dir(),
                                 progress=lambda _k, n: progress(n, 0, f"{n} E-Mails geprüft"), cancel=cancel)
        return {**res.__dict__, "kind": "mbox"}

    return manager.start("mbox", "MBOX-Import", worker, db_file)


def start_extraction(mode: str = "pending", db_file: str | Path | None = None) -> bool:
    """Liest Dokumente. Ist eine Ordnerauswahl aktiv, nur die aus ausgewählten Ordnern (E-Mail-Anhänge immer)."""
    def worker(conn, progress, cancel):  # noqa: ANN001
        ids = nasfolders.restrict_to_scope(conn, pipeline.pending_ids(conn, mode))
        res = pipeline.run_extraction(conn, mode=mode, ids=ids, progress=progress, cancel=cancel)
        return {**res.__dict__, "kind": "extract"}

    return manager.start("extract", "Texterkennung", worker, db_file)


def start_classification(mode: str = "pending", db_file: str | Path | None = None) -> bool:
    """``pending``: noch nicht eingestufte Dokumente; ``all``: alle nicht manuell geprüften neu einstufen."""
    def worker(conn, progress, cancel):  # noqa: ANN001
        ids = nasfolders.restrict_to_scope(conn, engine.pending_ids(conn, mode))
        res = engine.run_classification(conn, mode=mode, ids=ids, progress=progress, cancel=cancel)
        return {**res.__dict__, "kind": "classify"}

    return manager.start("classify", "Klassifizierung", worker, db_file)


def reconcile_stale_runs(conn: sqlite3.Connection) -> int:
    """Läufe, die als „läuft“ stehen, obwohl keiner aktiv ist (Programm wurde beendet), als abgebrochen markieren."""
    if manager.running():
        return 0
    n = 0
    for table in ("scan_runs", "processing_runs"):
        cur = conn.execute(f"UPDATE {table} SET status='cancelled', finished_at=datetime('now') WHERE status='running'")
        n += cur.rowcount
    conn.commit()
    return n
