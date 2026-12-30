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


def make_year_tree(root):
    """Erfundene Ordner: mehrere Jahre, Unterordner, ein Ordner ohne Jahr, Systemordner, Dateien im Startordner."""
    for rel in ("2024/Rechnungen", "2025/Rechnungen", "2026/Rechnungen", "2026/Versand/Lieferschein",
                "Belege 2026", "Allgemein/Verträge", "@eaDir/2026"):
        (root / rel).mkdir(parents=True)
    files = {
        "root": root / "start.txt",
        "y24": root / "2024" / "Rechnungen" / "a24.txt",
        "y25": root / "2025" / "Rechnungen" / "a25.txt",
        "y26": root / "2026" / "info26.txt",
        "y26r": root / "2026" / "Rechnungen" / "a26.txt",
        "y26v": root / "2026" / "Versand" / "Lieferschein" / "l26.txt",
        "b26": root / "Belege 2026" / "b26.txt",
        "allg": root / "Allgemein" / "Verträge" / "v.txt",
        "sys": root / "@eaDir" / "2026" / "thumb.txt",
    }
    for key, path in files.items():
        path.write_text(f"Inhalt {key}", encoding="utf-8")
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


# ---------------------------------------------------------------- Phase 2: synthetische Dokumente


def _font(size: int):
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


def text_image_png(lines: list[str], size: int = 44, width: int = 1700) -> bytes:
    """Rendert Zeilen als Bild (simuliert einen Scan); ohne echte Inhalte."""
    import io

    from PIL import Image, ImageDraw

    height = 80 + len(lines) * (size + 26)
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font = _font(size)
    y = 40
    for line in lines:
        draw.text((60, y), line, fill="black", font=font)
        y += size + 26
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def text_pdf(pages: list[list[str]]) -> bytes:
    """PDF mit echter Textebene."""
    import pymupdf as fitz

    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((60, y), line, fontsize=11)
            y += 18
    data = doc.tobytes()
    doc.close()
    return data


def scanned_pdf(lines: list[str]) -> bytes:
    """PDF, das nur ein Bild enthält (keine Textebene)."""
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=text_image_png(lines))
    data = doc.tobytes()
    doc.close()
    return data


def docx_bytes(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    import io

    import docx

    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table:
        t = d.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, val in enumerate(row):
                t.cell(r, c).text = val
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def xlsx_bytes(rows: list[list[object]], title: str = "Tabelle1") -> bytes:
    import io

    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


INVOICE_LINES = [
    "Muster Hausverwaltung GmbH",
    "Rechnungsnummer: RE-2024-0042",
    "Rechnungsdatum: 05.03.2024",
    "Leistungszeitraum: 01.01.2023 - 31.12.2023",
    "Gesamtbetrag: 1.234,56 EUR",
]


# ---------------------------------------------------------------- Phase 3: direkte Testdokumente


def add_document(conn, file_name: str, text: str = "", nas_path: str | None = None, extraction_status: str = "done",
                 sender: str | None = None, sender_name: str | None = None, subject: str | None = None,
                 **columns):
    """Legt ein Dokument samt Fundort in der Datenbank an (ohne Datei) – für Regel- und Zuordnungstests."""
    import hashlib

    sha = hashlib.sha256((file_name + text + (nas_path or "") + (subject or "")).encode()).hexdigest()
    cur = conn.execute(
        "INSERT INTO documents(sha256, file_name, file_type, size_bytes, extracted_text, extraction_status) "
        "VALUES (?,?,?,?,?,?)", (sha, file_name, file_name.rsplit(".", 1)[-1], len(text), text or None,
                                 extraction_status))
    doc_id = int(cur.lastrowid)
    for col, val in columns.items():
        conn.execute(f"UPDATE documents SET {col}=? WHERE id=?", (val, doc_id))
    email_id = None
    if sender or subject:
        mail = conn.execute(
            "INSERT INTO emails(message_hash, mbox_source, mbox_offset, sender, sender_name, subject) "
            "VALUES (?, 'x', 0, ?, ?, ?)", (sha + "m", sender, sender_name, subject))
        email_id = int(mail.lastrowid)
    conn.execute(
        "INSERT INTO document_locations(document_id, location_type, path, file_name, email_id) VALUES (?,?,?,?,?)",
        (doc_id, "nas" if nas_path else "email_attachment", nas_path or f"email:{sha[:8]}/0/{file_name}", file_name,
         email_id))
    conn.commit()
    return doc_id
