# Local Tax Document Manager (TaxPrep)

Lokale Windows-Anwendung zur **Vorauswahl steuerrelevanter Dokumente** (private Einkommensteuer, Vermietung und
Verpachtung). Sie erstellt **keine** Steuererklärung. Der Anwender prüft und korrigiert die Ergebnisse, die
steuerliche Beurteilung bleibt beim Steuerberater bzw. beim Anwender.

**Datenschutz:** vollständig lokal, keine Cloud, keine KI, keine Telemetrie, keine Uploads. Die Oberfläche ist nur
über `127.0.0.1` erreichbar. Originaldateien und die MBOX-Datei werden ausschließlich gelesen, nie verändert,
verschoben oder gelöscht.

**Stand: Phase 3** (Datenimport, Deduplizierung, Textextraktion mit OCR, Metadatenerkennung, regelbasierte Klassifizierung mit Immobilien- und Steuerjahr-Zuordnung, manuelle Prüfung). Siehe [ROADMAP.md](ROADMAP.md), [Entwicklungsauftrag](docs/Entwicklungsauftrag.md),
[ARCHITECTURE.md](ARCHITECTURE.md) und [CHANGELOG.md](CHANGELOG.md).

## Installation unter Windows 11 (ohne Installation von Python)

### Variante A: fertiges Paket (empfohlen, danach vollständig offline)

1. Im GitHub-Repository: **Actions → „Portable Windows-Paket bauen“ → Run workflow**. Nach wenigen Minuten steht
   unter dem Lauf die Datei **LocalTaxDocumentManager.zip** zum Herunterladen bereit (direkt als ZIP, nicht mehr
   doppelt verpackt). Sie bleibt nur 1 Tag erhalten. Weiter oben auf der Seite des Laufs („Summary“) stehen Größe
   und **SHA-256-Prüfsumme**. Alternativ einen Tag wie `v0.1.0` pushen, dann liegt das ZIP unter **Releases**.
2. ZIP entpacken (z. B. nach `C:\Steuerdokumente`) und `Start_Steuerdokumente.bat` doppelklicken.
   Der Browser öffnet die Anwendung unter `http://127.0.0.1:8501`.

Das Paket enthält Python, alle Bibliotheken und Tesseract-OCR mit deutschem Sprachpaket.

**Wenn Chrome den Download blockiert oder als gefährlich meldet:** Das Paket ist nicht digital signiert und bei jedem
Bau eine neue, Chrome unbekannte Datei mit vielen Programmdateien (`python.exe`, `tesseract.exe`, Bibliotheken). Chrome
bewertet solche Downloads nach Ruf und kann sie deshalb sperren, auch ohne dass Schadsoftware enthalten ist. Vor dem
Behalten prüfen:

1. In PowerShell im Download-Ordner `Get-FileHash .\LocalTaxDocumentManager.zip -Algorithm SHA256` ausführen und mit der
   Prüfsumme in der Zusammenfassung des Laufs (Actions) vergleichen. Stimmt sie überein, ist es genau die Datei, die
   GitHub gebaut hat. Das sagt nichts darüber, was die eingebundenen Bibliotheken enthalten.
2. Optional die Datei oder die Prüfsumme bei VirusTotal nachschlagen (Einzelmeldungen einer Engine bei Programmdateien
   ohne Signatur sind häufig Fehlalarme; viele Treffer wären ein Grund, nichts zu starten).
3. Erst dann in Chrome unter Downloads (`Strg+J`) über die drei Punkte **„Trotzdem behalten“** wählen.

Ohne Programmdateien im Download geht **Variante B** (Code → Download ZIP); dort fehlt allerdings Tesseract (OCR).

### Variante B: direkt aus dem Repository

Repository als ZIP herunterladen (**Code → Download ZIP**), entpacken, `Start_Steuerdokumente.bat` doppelklicken.
Beim ersten Start lädt das Skript einmalig eine portable Python-Umgebung in den Unterordner `runtime`
(Internet nötig, einige Minuten). Danach funktioniert alles offline.

**Update über einen vorhandenen Ordner:** Neue ZIP am besten in einen neuen Ordner entpacken und den Ordner `data` (Datenbank)
hinüberkopieren. Wird dennoch ein alter `runtime`-Ordner weiterverwendet, prüft die Startdatei die Module und installiert
fehlende automatisch nach (Internet nötig). Gescannte PDFs und Bilder brauchen Tesseract (OCR), das nur im fertigen Paket
(Variante A) enthalten ist.

Windows SmartScreen kann bei der heruntergeladenen `.bat` warnen: „Weitere Informationen → Trotzdem ausführen“.

## Bedienung

- **Starten:** `Start_Steuerdokumente.bat` (optional einmal `Desktop_Verknuepfung_erstellen.bat` ausführen).
- **Beenden:** in der Anwendung links **„Anwendung beenden“** klicken oder das schwarze Konsolenfenster schließen.
- **Datenquellen:** NAS-Startpfad wählen (z. B. `Z:\Dokumente`). Bei einem großen Archiv zuerst **„Ordnerstruktur
  einlesen“** (listet nur die Ordner auf), dann Ordner auswählen (Haken, „Alle auswählen / abwählen“, Vorschlag „Nur
  dieses Jahr auswählen“) und „NAS-Scan starten“: gescannt werden nur die Dateien in den ausgewählten Ordnern. Weitere
  Ordner oder Jahre lassen sich später dazunehmen. MBOX-Datei wählen und „MBOX einlesen“. Erneute Scans sind
  inkrementell; unveränderte Dateien werden nicht neu gehasht.
- **Texterkennung:** unter „Datenquellen“ Schritt 3: „Offene Dokumente lesen“. Läuft im Hintergrund, mit Fortschritt
  und Abbrechen (bereits Gelesenes bleibt). Gescannte PDFs und Bilder werden per OCR gelesen (je Seite einige
  Sekunden; große Archive brauchen entsprechend Zeit). „Fehlgeschlagene erneut versuchen“ wiederholt nur Problemfälle,
  „Alle neu lesen“ liest alles noch einmal (manuelle Korrekturen bleiben).
- **Dokumente:** Filter (Dateityp, Dokumentart, Lesestatus, Dokumentdatum, Einstufung), Detailansicht mit Vorschau,
  erkannten Metadaten samt Herkunft, Korrekturformular, erkanntem Text und Fundorten (NAS und/oder E-Mail).
  Korrigierte Werte gelten als manuell und werden nie überschrieben.
- **Fehlerprotokoll:** nicht lesbare Dateien oder defekte E-Mails; der Scan läuft trotzdem weiter.
- **Daten:** liegen im Ordner `data` neben der Anwendung (SQLite-Datenbank, extrahierte E-Mail-Anhänge).
  Zum Sichern oder Löschen genügt es, diesen Ordner zu kopieren bzw. zu löschen.

## Projektstruktur

```
src/taxdocs/            Anwendungscode (db, scanner, mbox_reader, ingest, repository, ...)
src/taxdocs/migrations/ nummerierte SQL-Migrationen
src/taxdocs/extraction/  Textgewinnung (parsers, ocr), Metadaten, Pipeline
src/taxdocs/ui/         Streamlit-Oberfläche (app.py, page_*.py)
tests/                  pytest, ausschließlich synthetische Daten
scripts/                bootstrap.ps1 (portable Laufzeit), build_portable.ps1 (Windows-Paket)
.github/workflows/      CI (ruff + pytest, Linux und Windows), Paketbau
.streamlit/config.toml  nur localhost, keine Telemetrie
```

## Entwicklung

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-dev.txt && pip install -e .
ruff check .
pytest
streamlit run src/taxdocs/ui/app.py
```

Tests verwenden ausschließlich synthetische Daten. Es dürfen **keine echten Unterlagen** eingecheckt werden
(`.gitignore` schließt Datenbanken, Dokumente, Exporte, MBOX-Dateien und `data/` aus). Die Umgebungsvariable
`TAXDOCS_DATA_DIR` legt das Datenverzeichnis fest.

Eine ausführliche Kurzanleitung steht in [Kurzanleitung.md](Kurzanleitung.md) (in der Anwendung: Seite „Anleitung“).

## Klassifizierung (Phase 3)

Reihenfolge: **Datenquellen** (Scan/Import) → **Offene Dokumente lesen** → **Klassifizierung** (Datenquellen oder
Regeln). Immobilien vorher unter **Immobilien** anlegen und mit Erkennungsmerkmalen (Adresse mit Hausnummer,
Kundennummer …) versehen, sonst werden Vermietungsunterlagen erkannt, aber keiner Immobilie zugeordnet.
Unklares landet in **Manuelle Prüfung**; dort lässt sich jedes Dokument übernehmen, korrigieren oder als nicht
relevant markieren, auch gesammelt. Alle Ergebnisse sind Vorschläge: jede Entscheidung hat Regel, Begründung,
Sicherheit und Zeitpunkt (Tab „Einstufung“ → „Historie und Begründung“). Eigene Regeln und Schwellenwerte unter
**Regeln**; nach Änderungen „Alle neu einstufen“ (manuell geprüfte Dokumente bleiben unverändert).

## Bekannte Einschränkungen (Phase 3)

- Es läuft immer nur ein Hintergrundauftrag; wird das Programm mittendrin beendet, gilt der Lauf als abgebrochen
  und ein neuer Start macht weiter.
- OCR-Qualität hängt vom Scan ab (Auflösung, Schräglage, Handschrift); schlecht gelesene Dokumente bleiben sichtbar
  und können über die Detailansicht geprüft werden. Metadaten werden nur bei klarer Bezeichnung übernommen.
- Nicht gelesen werden u. a. alte Office-Formate (.doc, .xls), ZIP-Archive und E-Mail-Dateien (.eml/.msg);
  sie erscheinen als „Dateityp nicht unterstützt“.
- Die Standardregeln sind ein Startpunkt, an echten Unterlagen noch nicht erprobt; Trefferquote und Schwellenwerte
  sind mit dem Anwender zu justieren. Die Kategorien-Zuordnung ersetzt keine steuerliche Beurteilung.
- Kein Export (Phase 4). Hibiscus-Integration (Phase 5) entfällt vorerst.
- Dateiauswahldialoge nutzen Windows-PowerShell; auf anderen Systemen ist der Pfad manuell einzugeben.
- Symbolische Verknüpfungen auf Ordner werden nicht verfolgt.
- Das Windows-Paket und die Startdateien sind in der Entwicklungsumgebung (Linux) nicht ausführbar getestet;
  getestet sind Kernlogik, Oberfläche (headless) und CI unter Linux und Windows.
