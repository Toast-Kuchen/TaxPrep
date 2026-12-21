# Architektur

## Überblick

```
Streamlit-UI (src/taxdocs/ui/app.py, nur 127.0.0.1)
        │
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

Manuelle Eingaben (Einstufung, Prüfstatus, Kommentare, Zuordnungen) liegen in Spalten bzw. Tabellen, die Scans
nie überschreiben. Ein erneuter Scan legt nur neue Dokumente und Fundorte an.

## Entscheidungen

- **SQLite + nummerierte SQL-Migrationen** statt ORM: wenig Abhängigkeiten, gut nachvollziehbar.
- **Eigener MBOX-Reader** statt `mailbox.mbox`, da dieser die Datei schreibend öffnen kann.
- **PowerShell-Dialoge** statt tkinter, da portable Python-Pakete kein tkinter enthalten.
- **Inkrementelle NAS-Scans** über (Pfad, Größe, mtime), damit Wiederholungsläufe schnell sind.
- **Datenschutz:** Bindung an 127.0.0.1, Telemetrie aus, keine Netzwerkzugriffe zur Laufzeit.
