"""Logos und Mailbilder erkennen (Signaturbilder, Social-Media-Icons, Tracking-Pixel).

Ein Dokument gilt als Mailbild, wenn es eine Bilddatei ist, **nur** aus E-Mails stammt (nie auf dem NAS gefunden) und
klein ist oder im Mailtext eingebettet war. Gleiche Bilder sind durch den Hash ohnehin schon ein einziges Dokument.
Die Erkennung entscheidet nichts endgültig: Sie spart nur die Texterkennung und stuft vorläufig als „vermutlich
nicht relevant“ ein, solange das Bild selbst keinen steuerlichen Hinweis liefert. Alles bleibt manuell korrigierbar.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from . import repository as repo
from . import settings as cfg


@dataclass(frozen=True)
class Policy:
    skip_ocr: bool = True
    auto: bool = True
    small_kb: int = 50
    inline_kb: int = 300

    @classmethod
    def from_db(cls, conn: sqlite3.Connection) -> Policy:
        return cls(skip_ocr=cfg.get_bool(conn, "mailimg.skip_ocr"), auto=cfg.get_bool(conn, "mailimg.auto"),
                   small_kb=max(1, cfg.get_int(conn, "mailimg.small_kb")),
                   inline_kb=max(1, cfg.get_int(conn, "mailimg.inline_kb")))


def is_mail_image(conn: sqlite3.Connection, document_id: int, policy: Policy) -> bool:
    """Bild, nur aus E-Mails, und klein oder (bis zur höheren Grenze) eingebettet."""
    row = conn.execute(
        "SELECT d.file_type, d.size_bytes, "
        "EXISTS (SELECT 1 FROM document_locations l WHERE l.document_id=d.id AND l.location_type='email_attachment') "
        "AS in_mail, "
        "EXISTS (SELECT 1 FROM document_locations l WHERE l.document_id=d.id AND l.location_type='nas') AS on_nas, "
        "COALESCE((SELECT MAX(ea.is_inline) FROM email_attachments ea WHERE ea.document_id=d.id), 0) AS inline "
        "FROM documents d WHERE d.id=?", (document_id,)).fetchone()
    if row is None or (row["file_type"] or "").lower() not in repo.IMAGE_TYPES:
        return False
    if not row["in_mail"] or row["on_nas"]:
        return False
    size = row["size_bytes"] or 0
    return size <= policy.small_kb * 1024 or (bool(row["inline"]) and size <= policy.inline_kb * 1024)
