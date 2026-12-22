# Architektur

## Überblick

```
Streamlit-UI (src/taxdocs/ui/app.py + page_*.py, nur 127.0.0.1)
        │
        ├── jobs.py        Hintergrundaufträge (ein Thread, eigene DB-Verbindung, Fortschritt, Abbruch)
        ├── extraction/    Textgewinnung und Metadaten (Phase 2)
        │     ├── parsers.py   PDF, Bilder, DOCX, XLSX, Text – erweiterbar per @register
        │     ├── ocr.py       Tesseract per Kommandozeile, Sprachwahl, Temp-Dateien nur kurz
        │     ├── metadata.py  reine Funktionen: Datum, Zeitraum, Betrag, Nummer, Aussteller, Dokumentart
        │     └── pipeline.py  Datei finden + Hash prüfen → lesen → Metadaten → speichern
        ├── overrides.py   manuelle Metadaten-Korrekturen (überstehen jedes erneute Lesen)
        ├── preview.py     Vorschau (PDF-Seite/Bild als PNG), rein lesend
        ├── ingest.py      NAS-Scan, MBOX-Import, Deduplizierung
        │     ├── scanner.py      rekursiver, rein lesender Dateiwalker (Windows-Langpfade)
        │     ├── mbox_reader.py  Streaming-Parser (mboxrd), öffnet die Datei nur mit "rb"
        │     └── hashing.py      SHA-256 blockweise
        ├── repository.py  Abfragen (Dashboard, Dokumentliste, Fehler, Einstellungen)
        ├── dialogs.py     Datei-/Ordnerdialoge via PowerShell
        └── db.py          SQLite + Migrationen (migrations/NNNN_*.sql)
```

Start: `Start_Steuerdokumente.bat` → portable Python in `runtime/` (vorgefertigt im Release-Paket oder per
`scripts/bootstrap.ps1` beim ersten Start) → `streamlit run`.

## Datenmodell (Kernprinzipien)

- **documents**: ein Datensatz je eindeutigem Inhalt (SHA-256). Keine Binärdaten in der Datenbank.
- **document_locations**: beliebig viele Fundorte je Dokument (`nas` mit Originalpfad, `email_attachment` mit
  logischer Referenz und Pfad der kontrollierten lokalen Kopie). Eindeutig über (Typ, Pfad).
- **emails / email_attachments**: Nachricht (Hash der Rohbytes, Message-ID, Offset in der MBOX) und Verknüpfung zu den
  Anhangsdokumenten.
- **document_tax_assignments**: steuerliche Zuordnung (Jahr, Kategorie, Immobilie, Quelle auto/manual) strikt getrennt
  vom Dokument; mehrere Jahre je Dokument möglich, Jahr optional.
- **classification_rules / classification_history**: konfigurierbare Regeln und nachvollziehbare Historie
  (Regel, Begründung, Konfidenz, Zeitpunkt, auto/manual).
- **transactions / document_transaction_links**: Vorbereitung für Hibiscus (Phase 5), ohne Funktion.
- **scan_runs / scan_errors**: Läufe und Fehlerprotokoll (nur Fehlertyp und Systemmeldung, keine Inhalte).
- **document_overrides**: manuelle Metadaten-Werte je Dokument und Feld. `documents` enthält stets den wirksamen Wert;
  die Herkunft je Feld (Dateiname, Label im Text, E-Mail, manuell) steht in `documents.metadata_json`.
- **processing_runs / processing_errors**: Läufe und Fehler der Textextraktion (und später der Klassifizierung).

Manuelle Eingaben (Einstufung, Prüfstatus, Kommentare, Zuordnungen) liegen in Spalten bzw. Tabellen, die Scans
nie überschreiben. Ein erneuter Scan legt nur neue Dokumente und Fundorte an.

Migrationen: `0001_initial` (Schema und Kategorien-Stammdaten), `0002_email_duplicates` (Dublettenmarkierung bei
gleicher Message-ID), `0003_extraction` (Extraktion, Metadaten, Korrekturen, Verarbeitungsläufe). Weitere Änderungen ausschließlich als neue Datei.

## Duplikate

- **Identisch:** gleicher SHA-256 → ein `documents`-Eintrag, mehrere `document_locations`. Bei E-Mails zusätzlich
  Rohbyte-Hash der Nachricht (`emails.message_hash`).
- **Gleiche Nachricht, anderer Rohinhalt** (gleiche Message-ID): wird erfasst und über `duplicate_of_email_id`
  markiert, nie stillschweigend verworfen.
- **Ähnlich, aber nicht identisch** (z. B. neu gescannte Rechnung): wird bewusst *nicht* als identisch behandelt.
  Die Tabelle `documents` bietet Platz für spätere Inhalts-Fingerabdrücke (eigene Migration, Phase 2/3).

## Fehler und Abbruch

Einzelne Dateien oder Nachrichten, die Fehler auslösen, landen in `scan_errors` (Fehlertyp, Systemmeldung, Ort) und
stoppen den Lauf nicht. Wird ein Lauf von außen abgebrochen (Streamlit bei einem Klick während des Scans), steht er
danach als `cancelled` in `scan_runs`; bereits erfasste Daten bleiben bestehen.

## Entscheidungen

- **SQLite + nummerierte SQL-Migrationen** statt ORM: wenig Abhängigkeiten, gut nachvollziehbar.
- **Eigener MBOX-Reader** statt `mailbox.mbox`, da dieser die Datei schreibend öffnen kann.
- **PowerShell-Dialoge** statt tkinter, da portable Python-Pakete kein tkinter enthalten.
- **Inkrementelle NAS-Scans** über (Pfad, Größe, mtime), damit Wiederholungsläufe schnell sind.
- **Datenschutz:** Bindung an 127.0.0.1, Telemetrie aus, keine Netzwerkzugriffe zur Laufzeit.
- **Tests:** nur synthetische Daten; `tests/helpers.py` erzeugt Verzeichnisbäume und MBOX-Dateien. Die Oberfläche
  wird mit `streamlit.testing.v1.AppTest` headless geprüft.
- **Hintergrundaufträge:** Scan, Import und Texterkennung laufen in einem Thread mit eigener Datenbankverbindung;
  die Oberfläche zeigt den Fortschritt (aktualisiert nur diesen Bereich) und kann abbrechen. Es läuft immer nur ein
  Auftrag, weil SQLite nur einen Schreiber zulässt. Beendet man das Programm mitten im Lauf, wird der Lauf beim
  nächsten Start als `cancelled` markiert.
- **Originale sind unantastbar:** Dateien werden nur gelesen (`rb`, PyMuPDF/openpyxl/python-docx im Lesemodus); vor
  jedem Lesen wird der Hash geprüft. Tests vergleichen Inhalt, Größe und Zeitstempel vorher/nachher.
- **OCR:** Tesseract als Programm statt Python-Paket (keine zusätzliche Abhängigkeit, im Windows-Paket enthalten).
  Zwischenbilder liegen kurz in `data/tmp` und werden danach gelöscht.
- **Metadaten ohne Raten:** Ein Wert wird nur übernommen, wenn eine Bezeichnung oder ein eindeutiges Muster ihn stützt;
  sonst bleibt das Feld leer und das Dokument zur Prüfung sichtbar.
