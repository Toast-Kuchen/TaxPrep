"""Erzeugt synthetische Testdaten (keine echten Dokumente)."""

from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path

PDF_BYTES = b"%PDF-1.4\n% synthetisches Testdokument\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG_BYTES = bytes.fromhex("89504e470d0a1a0a0000000d49484452") + b"synthetic"


def make_tree(root: Path) -> dict[str, Path]:
    (root / "2023" / "Rechnungen").mkdir(parents=True)
    (root / "Sonstiges").mkdir()
    files = {
        "a": root / "2023" / "Rechnungen" / "rechnung.pdf",
        "a_copy": root / "Sonstiges" / "kopie_rechnung.pdf",
        "b": root / "scan.jpg",
        "c": root / "Sonstiges" / "notiz.txt",
        "d": root / "Sonstiges" / "ohne_endung",
    }
    files["a"].write_bytes(PDF_BYTES)
    files["a_copy"].write_bytes(PDF_BYTES)
    files["b"].write_bytes(b"\xff\xd8\xff fake jpeg")
    files["c"].write_text("irgendein Text", encoding="utf-8")
    files["d"].write_bytes(b"binary\x00data")
    return files


def build_message(subject: str, attachments: list[tuple[str, bytes, str, str]] = (), body: str = "Hallo\nFrom nobody") -> EmailMessage:
    m = EmailMessage()
    m["From"] = "Hausverwaltung <info@hv.example>"
    m["To"] = "ich@example.org"
    m["Subject"] = subject
    m["Date"] = "Tue, 05 Mar 2024 10:00:00 +0100"
    m["Message-ID"] = f"<{abs(hash(subject))}@example>"
    m.set_content(body)
    for name, data, maintype, subtype in attachments:
        m.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return m


def mbox_bytes(messages: list[EmailMessage]) -> bytes:
    out = b""
    for i, m in enumerate(messages):
        raw = m.as_bytes()
        # mboxrd-Escaping
        lines = [(b">" + ln if ln.lstrip(b">").startswith(b"From ") else ln) for ln in raw.split(b"\n")]
        out += f"From {i}@xxx Mon Mar  4 08:00:00 2024\n".encode() + b"\n".join(lines) + b"\n\n"
    return out
