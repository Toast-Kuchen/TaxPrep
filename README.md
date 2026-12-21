# Local Tax Document Manager

Lokale Windows-Anwendung zur Vorauswahl steuerrelevanter Dokumente (private Einkommensteuer, Vermietung und
Verpachtung). Sie erstellt **keine** Steuererklärung. Der Anwender prüft die Ergebnisse, die steuerliche Beurteilung
übernimmt der Steuerberater.

**Datenschutz:** vollständig lokal, keine Cloud, keine KI, keine Telemetrie. Die Oberfläche ist nur über
`127.0.0.1` erreichbar. Originaldateien und die MBOX-Datei werden ausschließlich gelesen.

**Stand: Phase 1** (Grundgerüst, Datenimport, Deduplizierung, Dokumentenübersicht). Siehe [ROADMAP.md](ROADMAP.md).

## Nutzung unter Windows 11 (ohne Installation)

### Variante A – fertiges Paket (empfohlen, danach offline nutzbar)

1. Diesen Ordner in ein **privates** GitHub-Repository hochladen.
2. Im Repository: **Actions → „Portable Windows-Paket bauen“ → Run workflow**. Nach wenigen Minuten steht unter
   dem Lauf das Artefakt **LocalTaxDocumentManager** (ZIP) zum Download bereit.
   (Alternativ einen Tag wie `v0.1.0` pushen, dann erscheint das ZIP unter **Releases**.)
3. ZIP entpacken und `Start_Steuerdokumente.bat` doppelklicken. Der Browser öffnet sich mit der Anwendung.

Das Paket enthält Python, alle Bibliotheken und Tesseract-OCR. Es muss nichts installiert werden.

### Variante B – direkt aus dem Repository

Repository als ZIP herunterladen (**Code → Download ZIP**), entpacken, `Start_Steuerdokumente.bat` doppelklicken.
Beim ersten Start lädt das Skript einmalig eine portable Python-Umgebung in den Unterordner `runtime` (Internet nötig,
einige Minuten). Danach funktioniert alles offline.

### Bedienung

- **Starten:** `Start_Steuerdokumente.bat` (optional `Desktop_Verknuepfung_erstellen.bat` ausführen).
- **Beenden:** in der Anwendung links „Anwendung beenden“ klicken oder das schwarze Konsolenfenster schließen.
- **Datenquellen:** NAS-Startpfad wählen und „NAS-Scan starten“. MBOX-Datei wählen und „MBOX einlesen“.
  Erneute Scans sind inkrementell; unveränderte Dateien werden nicht neu gehasht.
- **Dokumente:** Filter, Fundorte (NAS und/oder E-Mail), Originaldatei öffnen.
- **Daten:** liegen im Ordner `data` neben der Anwendung (SQLite-Datenbank, extrahierte E-Mail-Anhänge).
  Zum Sichern oder Löschen genügt es, diesen Ordner zu kopieren bzw. zu löschen.
- Windows SmartScreen kann bei der heruntergeladenen `.bat` warnen: „Weitere Informationen → Trotzdem ausführen“.

## Entwicklung

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-dev.txt && pip install -e .
pytest
streamlit run src/taxdocs/ui/app.py
```

Tests verwenden ausschließlich synthetische Daten. Es dürfen keine echten Unterlagen eingecheckt werden
(`.gitignore` schließt Datenbanken, Dokumente, Exporte und `data/` aus).

## Bekannte Einschränkungen (Phase 1)

- Scan läuft synchron in der Oberfläche; währenddessen nicht klicken.
- Noch keine Textextraktion, OCR, Vorschau, Klassifizierung, Immobilien, Korrekturen oder Export (Phasen 2–4).
- Dateiauswahldialoge nutzen Windows-PowerShell; auf anderen Systemen ist der Pfad manuell einzugeben.
