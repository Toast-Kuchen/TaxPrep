# Local Tax Document Manager (TaxPrep)

Lokale Windows-Anwendung zur **Vorauswahl steuerrelevanter Dokumente** (private Einkommensteuer, Vermietung und
Verpachtung). Sie erstellt **keine** Steuererklärung. Der Anwender prüft und korrigiert die Ergebnisse, die
steuerliche Beurteilung bleibt beim Steuerberater bzw. beim Anwender.

**Datenschutz:** vollständig lokal, keine Cloud, keine KI, keine Telemetrie, keine Uploads. Die Oberfläche ist nur
über `127.0.0.1` erreichbar. Originaldateien und die MBOX-Datei werden ausschließlich gelesen, nie verändert,
verschoben oder gelöscht.

**Stand: Phase 1** (Grundgerüst, Datenimport, Deduplizierung, Dokumentenübersicht). Siehe [ROADMAP.md](ROADMAP.md), [Entwicklungsauftrag](docs/Entwicklungsauftrag.md),
[ARCHITECTURE.md](ARCHITECTURE.md) und [CHANGELOG.md](CHANGELOG.md).

## Installation unter Windows 11 (ohne Installation von Python)

### Variante A: fertiges Paket (empfohlen, danach vollständig offline)

1. Im GitHub-Repository: **Actions → „Portable Windows-Paket bauen“ → Run workflow**. Nach wenigen Minuten steht
   unter dem Lauf das Artefakt **LocalTaxDocumentManager** (ZIP) bereit. Es bleibt nur 1 Tag erhalten.
   Alternativ einen Tag wie `v0.1.0` pushen, dann liegt das ZIP unter **Releases**.
2. ZIP entpacken (z. B. nach `C:\Steuerdokumente`) und `Start_Steuerdokumente.bat` doppelklicken.
   Der Browser öffnet die Anwendung unter `http://127.0.0.1:8501`.

Das Paket enthält Python, alle Bibliotheken und (für Phase 2) Tesseract-OCR mit deutschem Sprachpaket.

### Variante B: direkt aus dem Repository

Repository als ZIP herunterladen (**Code → Download ZIP**), entpacken, `Start_Steuerdokumente.bat` doppelklicken.
Beim ersten Start lädt das Skript einmalig eine portable Python-Umgebung in den Unterordner `runtime`
(Internet nötig, einige Minuten). Danach funktioniert alles offline.

Windows SmartScreen kann bei der heruntergeladenen `.bat` warnen: „Weitere Informationen → Trotzdem ausführen“.

## Bedienung

- **Starten:** `Start_Steuerdokumente.bat` (optional einmal `Desktop_Verknuepfung_erstellen.bat` ausführen).
- **Beenden:** in der Anwendung links **„Anwendung beenden“** klicken oder das schwarze Konsolenfenster schließen.
- **Datenquellen:** NAS-Startpfad wählen (z. B. `Z:\Dokumente`) und „NAS-Scan starten“. MBOX-Datei wählen und
  „MBOX einlesen“. Erneute Scans sind inkrementell; unveränderte Dateien werden nicht neu gehasht.
- **Dokumente:** Filter, Fundorte (NAS und/oder E-Mail), Originaldatei öffnen.
- **Fehlerprotokoll:** nicht lesbare Dateien oder defekte E-Mails; der Scan läuft trotzdem weiter.
- **Daten:** liegen im Ordner `data` neben der Anwendung (SQLite-Datenbank, extrahierte E-Mail-Anhänge).
  Zum Sichern oder Löschen genügt es, diesen Ordner zu kopieren bzw. zu löschen.

## Projektstruktur

```
src/taxdocs/            Anwendungscode (db, scanner, mbox_reader, ingest, repository, ...)
src/taxdocs/migrations/ nummerierte SQL-Migrationen
src/taxdocs/ui/app.py   Streamlit-Oberfläche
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

## Bekannte Einschränkungen (Phase 1)

- Der Scan läuft synchron in der Oberfläche; währenddessen nicht klicken (ein Klick bricht den Lauf ab, bereits
  erfasste Dateien bleiben erhalten, der nächste Scan macht weiter).
- Noch keine Textextraktion, OCR, Vorschau, Klassifizierung, Immobilien, Korrekturen oder Export (Phasen 2 bis 4).
- Dateiauswahldialoge nutzen Windows-PowerShell; auf anderen Systemen ist der Pfad manuell einzugeben.
- Symbolische Verknüpfungen auf Ordner werden nicht verfolgt.
- Das Windows-Paket und die Startdateien sind in der Entwicklungsumgebung (Linux) nicht ausführbar getestet;
  getestet sind Kernlogik, Oberfläche (headless) und CI unter Linux und Windows.
