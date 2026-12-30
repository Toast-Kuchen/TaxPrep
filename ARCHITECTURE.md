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
        ├── classification/  regelbasierte Vorauswahl (Phase 3)
        │     ├── default_rules.json  87 Standardregeln (nur allgemeine Begriffe, keine echten Namen)
        │     ├── rules.py       Regeln laden/anlegen/ändern, Abgleich mit Dokumentbereichen
        │     ├── properties.py  Immobilien-Stammdaten, Erkennungsmerkmale, Zuordnung
        │     ├── years.py       Steuerjahr-Vorschlag (Zahlung > Leistungszeitraum > Rechnung > Dokumentdatum)
        │     ├── flags.py       Prüfhinweise (Kategorie/Immobilie/Jahr unsicher, kein Text, Abgrenzung)
        │     ├── engine.py      reine Entscheidungsfunktion + Lauf (schreibt Zuordnung und Historie)
        │     └── manual.py      manuelle Korrekturen, Übernehmen, Zurücksetzen, Sammelaktionen
        ├── nasfolders.py  Ordnerstruktur des NAS einlesen, Ordnerauswahl, Jahresvorschlag, Arbeitsbereich
        ├── overrides.py   manuelle Metadaten-Korrekturen (überstehen jedes erneute Lesen)
        ├── preview.py     Vorschau (PDF-Seite/Bild als PNG), rein lesend
        ├── ingest.py      NAS-Scan, MBOX-Import, Deduplizierung
        │     ├── scanner.py      rekursiver, rein lesender Dateiwalker (Windows-Langpfade), auch nur für Ordner
        │     ├── mbox_reader.py  Streaming-Parser (mboxrd), öffnet die Datei nur mit "rb"
        │     └── hashing.py      SHA-256 blockweise
        ├── repository.py  Abfragen (Dashboard, Dokumentliste, Fehler, Einstellungen)
        ├── dialogs.py     Datei-/Ordnerdialoge via PowerShell
        └── db.py          SQLite + Migrationen (migrations/NNNN_*.sql)
```

Start: `Start_Steuerdokumente.bat` → portable Python in `runtime/` (vorgefertigt im Release-Paket oder per
`scripts/bootstrap.ps1` beim ersten Start) → `streamlit run`.

Dokumentenseite: Die Tabelle ist ein `st.dataframe` mit `selection_mode=["multi-row", "single-cell"]` (Streamlit ≥ 1.49).
Ein Klick in eine Zelle (`selection.cells`) wählt die Zeile für die Detailansicht unter der Tabelle und färbt sie ein
(`_clicked_row`, `_highlight`); die Kästchen links (`selection.rows`) gelten nur für Sammelaktionen
(`ui/bulk_panel.py`, `classification/manual.bulk_*`), die sich auf die angehakten Zeilen oder die ganze gefilterte Liste
beziehen. Beide Auswahlen sind unabhängig voneinander. Sie gelten nur für genau diese Liste (Schlüssel enthält Filter und
Zeilen) und werden nach jeder Sammelaktion geleert. `taxdocs.diagnostics` meldet eine zu alte Streamlit-Version wie ein
fehlendes Modul, damit der Start-Batch sie aktualisiert.

Logos und Mailbilder (`mailimages.py`): Ein Dokument ist ein Mailbild, wenn es eine Bilddatei ist, nur Fundorte vom Typ
`email_attachment` hat (nie `nas`) und klein oder (bis zu einer höheren Grenze) eingebettet ist (`email_attachments.is_inline`).
Die Extraktion überspringt diese Bilder (Status `skipped`, Datei wird nicht geöffnet); die Klassifizierung blendet
für sie Betreff, Absender und Aussteller der Mail aus und stuft sie ohne eigenen Treffer vorläufig als `not_relevant` ein.
Einstellungen: `mailimg.skip_ocr`, `mailimg.auto`, `mailimg.small_kb`, `mailimg.inline_kb`.

Modulprüfung: `taxdocs.diagnostics` prüft per `importlib`, ob alle in `requirements.txt` geforderten Pakete (u. a. PyMuPDF,
python-docx, openpyxl) vorhanden sind. Die Startdatei ruft sie bei jedem Start auf und installiert fehlende Pakete nach
(`pip install -r requirements.txt`); die Oberfläche zeigt Fehlendes als Meldung und sperrt das Lesen, damit keine
Dokumente fälschlich als „Lesefehler“ markiert werden. Die Prüfung enthält keine Pfade oder Dokumentinhalte.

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
- **nas_folders**: Ordnerstruktur je Startpfad (`root`, relativer Pfad mit `/`, Ebene, Dateien direkt im Ordner) und die
  Auswahl `selected`, welche Ordner der Scan liest. Neu eingelesene Ordner sind nie ausgewählt; ein erneutes Einlesen
  behält die Auswahl. Nur Ordnernamen und Zahlen, keine Dateiinhalte.
- **scan_runs / scan_errors**: Läufe und Fehlerprotokoll (nur Fehlertyp und Systemmeldung, keine Inhalte).
- **document_overrides**: manuelle Metadaten-Werte je Dokument und Feld. `documents` enthält stets den wirksamen Wert;
  die Herkunft je Feld (Dateiname, Label im Text, E-Mail, manuell) steht in `documents.metadata_json`.
- **processing_runs / processing_errors**: Läufe und Fehler der Textextraktion (und später der Klassifizierung).

Manuelle Eingaben (Einstufung, Prüfstatus, Kommentare, Zuordnungen) liegen in Spalten bzw. Tabellen, die Scans
nie überschreiben. Ein erneuter Scan legt nur neue Dokumente und Fundorte an.

Migrationen: `0001_initial` (Schema und Kategorien-Stammdaten), `0002_email_duplicates` (Dublettenmarkierung bei
gleicher Message-ID), `0003_extraction` (Extraktion, Metadaten, Korrekturen, Verarbeitungsläufe),
`0004_classification` (Regelverwaltung, Immobilien-Merkmale, Sicherheit/Grundlage je Zuordnung, Prüfhinweise).
Weitere Änderungen ausschließlich als neue Datei.

## Klassifizierung (Phase 3)

- **Reine Entscheidung, getrennte Speicherung:** `engine.decide` bekommt Text, Dateiname, Pfade, E-Mail-Angaben,
  Metadaten, Regeln, Immobilien-Merkmale und Schwellenwerte und liefert Status, Zuordnungen und eine vollständige
  Begründung; `apply_decision` schreibt nur automatische Zeilen (`source='auto'`) und überspringt manuell geprüfte
  Dokumente. Dadurch bleibt die Logik ohne Datenbank testbar.
- **Sicherheit:** Treffer einer Kategorie werden per Noisy-OR verrechnet (`1 − Π(1 − w)`); Treffer außerhalb der
  ersten 800 Zeichen zählen mit Faktor 0,6. Schwellen (veränderbar unter „Regeln“): relevant ≥ 0,75, potenziell
  ≥ 0,35, Mindestabstand zur zweitbesten Kategorie 0,15. Gegenindizien (`effect='not_relevant'`) wirken nur, wenn
  kein positives Signal die Schwelle „potenziell“ erreicht – eine Spende in einem Newsletter bleibt in der Prüfung.
- **Immobilien:** belastbare Merkmale (Stärke ≥ 0,8: Adresse mit Hausnummer, Kunden-/Vertragsnummer) erlauben
  Sicherheiten bis 0,95, schwache bleiben bei 0,75 gedeckelt, der Aussteller allein bei 0,45. Zuordnung nur, wenn
  kein zweiter Kandidat innerhalb des Mindestabstands liegt; sonst `immobilie_mehrdeutig` und keine Zuordnung.
  Eine erkannte Immobilie stärkt nur Vermietungskategorien, die schon eigene Treffer haben (+0,3).
- **Steuerjahr** gehört an die Zuordnung (`document_tax_assignments`), nicht an das Dokument: ein Dokument kann
  mehreren Jahren zugeordnet werden, das Jahr darf offen bleiben (dann `jahr_unklar`).
- **Historie:** `classification_history` erhält nur dann einen neuen Eintrag, wenn sich Status, Kategorie, Immobilie,
  Jahre oder Hinweise ändern; `details_json` hält Treffer, Gegenindizien, Immobilien-Kandidaten und Jahresgrundlage.
- **Manuell vor automatisch:** `documents.manually_reviewed=1` und Zeilen mit `source='manual'` werden von keinem
  Lauf geändert; „Zurücksetzen“ ist ausdrücklich eine manuelle Aktion mit eigenem Historieneintrag.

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
- **Ordnerauswahl und Arbeitsbereich:** Der Scan eines großen NAS-Archivs beginnt mit einem reinen Verzeichnislisting
  (`nasfolders.read_structure`, als Hintergrundauftrag). Gescannt werden die Dateien **direkt** in ausgewählten Ordnern
  (`scanner.iter_files_in`, `ingest.scan_nas(folders=…)`); ein Haken nimmt in der Oberfläche standardmäßig die
  Unterordner mit. Der Jahresvorschlag nimmt alle Ordner, in deren Pfad die Jahreszahl als eigene Zahl vorkommt. Der
  „Arbeitsbereich“ (`nasfolders.scope_document_ids`: alle E-Mail-Anhänge plus Dokumente mit einem Fundort in einem
  ausgewählten Ordner) begrenzt Texterkennung, Einstufung, die Standardansicht der Dokumentenliste, die Prüfwarteschlangen
  und die Dokumentzahlen im Dashboard (überall über die temporäre Tabelle `scope_documents`). Er ist nur aktiv, wenn für den
  gespeicherten NAS-Pfad eine Struktur eingelesen ist und der Schalter `nas.scope_limit` an ist; nichts wird gelöscht.
