# Changelog

## 0.3.7 (Fehlerbehebung: Seite „Dokumente“)

- **Behoben:** Die Seite „Dokumente“ brach mit „AttributeError: 'float' object has no attribute 'split'“ ab, sobald die
  Liste ein Dokument ohne Fundort enthielt. Ein solches Dokument entsteht, wenn sich der Inhalt einer Datei im NAS
  ändert und der Ordner erneut gescannt wird: Der Fundort wandert zum neuen Dokument, das alte bleibt ohne Fundort
  übrig. Die Spalte „Quelle“ (seit 0.3.5) bekam für dieses Dokument einen fehlenden Wert (bei pandas 3 ein `NaN`
  statt `None`) und konnte ihn nicht verarbeiten. Sie zeigt jetzt **„kein Fundort“**. Es wird nichts gelöscht oder
  verändert; alle Quellenfilter funktionieren weiter.
- Tests: Spaltenlogik mit `None`, `NaN` und leerem Text; Seite mit einem Dokument ohne Fundort (alle Quellenfilter,
  Originale im NAS unverändert). Beide Tests scheitern mit dem alten Code.

## 0.3.6 (Datenquellen: Ordnerauswahl für den NAS-Scan)

- Anlass: Bei einem NAS-Archiv über viele Jahre ist ein Scan über den ganzen Startordner nicht handhabbar.
- **„Ordnerstruktur einlesen“** (Datenquellen, Schritt 1): listet alle Ordner unterhalb des Startpfads samt der Zahl der
  Dateien auf. Es werden nur Ordner gezählt, keine Datei geöffnet oder gelesen; das geht auch bei großen Archiven
  schnell. Ergebnis und Auswahl stehen in der lokalen Datenbank. **„Neu einlesen“** übernimmt Änderungen auf dem NAS:
  die Auswahl bleibt, neue Ordner sind nie von selbst ausgewählt, verschwundene Ordner werden entfernt.
- **Auswahl:** Tabelle mit Haken je Ordner (eingerückt, mit Dateizahl im Ordner und samt Unterordnern, erkannter
  Jahreszahl und Pfad), **„Alle auswählen“** und **„Alle abwählen“**, Filter „Ordner enthält“, Anzeige „nur
  ausgewählte / nur nicht ausgewählte“ und „Bis Ebene“, **„Angezeigte auswählen / abwählen“**. Ein Haken nimmt
  standardmäßig alle Unterordner mit (abschaltbar). Jede Änderung wird sofort gespeichert.
- **Vorschlag „Jahr“:** Ordner, in deren Pfad ein Jahr als eigene Zahl steht („2026“, „Belege 2026“), samt Unterordnern.
  „Nur dieses Jahr auswählen“ ersetzt die Auswahl, „Dieses Jahr dazunehmen“ ergänzt sie, sodass man mit dem laufenden
  Jahr beginnt und später Jahr für Jahr weitere Ordner hinzufügt. Voreingestellt ist das laufende Jahr, sonst das
  neueste frühere vorhandene.
- **„NAS-Scan starten“** liest, sobald eine Ordnerstruktur eingelesen ist, nur die Dateien **direkt** in den
  ausgewählten Ordnern (ein Ordner ohne Haken im Unterordner bleibt also außen vor). Ohne Struktur und ohne Auswahl
  ändert sich nichts: dann wird wie bisher der ganze Startpfad gescannt. Sind Struktur da und kein Ordner ausgewählt,
  ist der Scan gesperrt, damit nicht versehentlich alles gelesen wird.
- **Arbeitsbereich** (Schalter „… auf ausgewählte Ordner beschränken“, standardmäßig an, sobald eine Struktur
  eingelesen ist): „Offene Dokumente lesen“ (OCR) und „Einstufen“ betreffen nur Dokumente aus ausgewählten Ordnern
  **und alle E-Mail-Anhänge**. Die Dokumentenübersicht zeigt standardmäßig ebenfalls nur diese (Auswahlfeld
  „Ordnerauswahl“, umschaltbar auf „alle erfassten Dokumente“). Früher erfasste Dokumente aus nicht ausgewählten
  Ordnern bleiben unverändert in der Datenbank und werden nicht gelöscht; ein Dokument, das an mehreren Orten liegt,
  zählt, sobald einer davon ausgewählt ist. Auch **„Manuelle Prüfung“** (Warteschlangen und Sammelaktionen) und die
  Dokumentzahlen im **Dashboard** folgen diesem Schalter, sodass alte Jahrgänge dort nicht mehr auftauchen
  (E-Mails und Scanfehler werden weiter vollständig gezählt).
- Systemordner von NAS und Windows (`@eaDir`, `#recycle`, `$RECYCLE.BIN`, `System Volume Information` u. a.) werden
  weder gezählt noch gescannt, auch nicht im Scan über den ganzen Startpfad.
- Technik: Migration `0005_nas_folders.sql` (Tabelle `nas_folders`), Modul `taxdocs/nasfolders.py`,
  `scanner.iter_files_in`, `ingest.scan_nas(..., folders=…)`, Hintergrundauftrag `jobs.start_folder_read`,
  `DocumentFilter.in_scope`, Oberfläche `ui/panel_folders.py`. Originale werden nur lesend geöffnet; Tests prüfen, dass
  sie unverändert bleiben. In der Klassifizierung zählt „unverändert (manuell geprüft)“ jetzt auch bei begrenzten Läufen.

## 0.3.5 (Dokumentenübersicht: Filter „Quelle“)

- Neuer Filter **Quelle** oben in der Dokumentenübersicht: alle, NAS, E-Mail, nur NAS, nur E-Mail oder in beiden.
  Dasselbe Dokument kann im NAS liegen und als E-Mail-Anhang vorkommen (gleicher Inhalt = ein Dokument); „NAS“ und
  „E-Mail“ zeigen alles, was dort (auch) liegt, „nur …“ und „in beiden“ trennen die Fälle scharf. Der Filter lässt sich
  mit allen anderen verbinden, auch mit dem Logo-Filter.
- Unter dem Filter steht, wie viele Dokumente im gesamten Bestand nur im NAS, nur als E-Mail-Anhang und an beiden Orten
  liegen. Die Spalte „Quelle“ der Tabelle zeigt es weiterhin je Dokument.
- Technik: `DocumentFilter.source`, `repository.SOURCE_LABELS` und `repository.source_counts`; ein unbekannter Wert
  löst einen Fehler aus, statt stillschweigend alles zu zeigen.

## Unveröffentlicht (Auslieferung des Windows-Pakets)

- Anlass: Chrome blockierte den Download des Pakets als gefährlich (23.12.2026).
- Der Workflow „Portable Windows-Paket bauen“ lädt die ZIP jetzt mit `archive: false` hoch, also direkt und nicht mehr
  als ZIP in einer ZIP (upload-artifact v7). Der Name des Artefakts ist jetzt der Dateiname `LocalTaxDocumentManager.zip`.
- Größe und SHA-256-Prüfsumme der ZIP stehen in der Zusammenfassung des Laufs; README beschreibt die Prüfung und das
  Vorgehen bei einer Chrome-Warnung.
- Unverändert: Das Paket ist nicht signiert. Ob Chrome es nun durchlässt, hängt von dessen Ruf-Bewertung ab und lässt
  sich hier nicht vorab prüfen.

## 0.3.4 (Dokumentenseite: Klick in die Zeile zeigt das Dokument)

- **Klick irgendwo in eine Zeile** der Tabelle zeigt das Dokument sofort darunter mit allen Details; die Zeile ist gelb
  hinterlegt. Ein Häkchen ist dafür nicht mehr nötig.
- **Die Kästchen ganz links gelten nur noch für Sammelaktionen.** Angehakte Zeilen öffnen „Sammelaktionen“ direkt unter
  der Tabelle (Anzahl der Häkchen steht in der Überschrift); Häkchen und Klick sind voneinander unabhängig, die
  Detailansicht bleibt beim Anhaken stehen. Die Hinweismeldung „Für die Detailansicht genau eine Zeile auswählen“ entfällt.
- Technik: `st.dataframe` mit `selection_mode=["multi-row", "single-cell"]`. Das braucht **Streamlit 1.49 oder neuer**:
  `requirements.txt` fordert jetzt `streamlit>=1.49`, und die Modulprüfung beim Start (`taxdocs.diagnostics`) meldet
  eine ältere Version wie ein fehlendes Modul, sodass `Start_Steuerdokumente.bat` sie aktualisiert (Internet nötig).

## 0.3.3 (Logos und Mailbilder automatisch erkennen)

- **Erkennung:** Ein Bild gilt als Logo oder Mailbild, wenn es **nur aus E-Mails** stammt (nie auf dem NAS gefunden)
  und **klein** (bis 50 KB) oder **im Mailtext eingebettet** (bis 300 KB) ist. Größere eingebettete oder angehängte
  Bilder bleiben unberührt, sie könnten echte Scans sein. Beide Grenzen sind unter „Regeln“ einstellbar.
- **Texterkennung wird übersprungen:** Für solche Bilder startet keine OCR, die Datei wird nicht einmal geöffnet
  (Lesestatus „übersprungen (Logo/Mailbild)“). Messung mit 300 erfundenen Logos: 0,1 s statt 50 s. Wird das
  Überspringen ausgeschaltet, liest „Fehlgeschlagene erneut versuchen“ die Bilder nachträglich.
- **Vorläufig „vermutlich nicht relevant“:** Solche Bilder werden beim Einstufen automatisch so markiert, **wenn ihr
  eigener Dateiname oder Text keinen steuerlichen Hinweis liefert**. Betreff und Absender der Mail zählen für das Bild
  nicht (ein Logo im Anhang einer „Grundsteuerbescheid“-Mail ist kein Bescheid). Die Begründung steht in der
  Historie. Manuell geprüfte Dokumente bleiben unverändert, die Einstufung ist jederzeit änderbar.
- Beides lässt sich unter „Regeln“ → „Logos und Mailbilder (automatisch erkennen)“ ein- und ausschalten. Für bereits
  eingelesene Dokumente: „Alle neu einstufen“.
- Neue Einstellungen `mailimg.*` (keine Migration nötig), neues Modul `taxdocs.mailimages`.

## 0.3.2 (Dokumentenseite: Zeilenauswahl, Sammelaktionen, alle Einträge)

- **Details per Klick:** Das Auswahlfeld „Dokument-Details“ entfällt. Ein Klick auf das Kästchen links in der Tabelle
  zeigt das Dokument mit allen Details darunter (Vorschau, Einstufung, Metadaten, Text, Fundorte).
- **Mehrfachauswahl und Sammelaktionen:** Mehrere Zeilen markieren oder „alle Dokumente der Liste“ wählen, dann
  Vorschläge übernehmen, als nicht relevant markieren, auf automatische Einstufung zurücksetzen oder einer
  Steuerkategorie mit Steuerjahr und Immobilie zuordnen (bisherige Zuordnungen ersetzen oder ergänzen). Ab 26
  Dokumenten und bei „alle der Liste“ ist eine ausdrückliche Bestätigung nötig. Jede Sammelaktion läuft in **einer**
  Transaktion (5000 Dokumente in unter einer Sekunde) und bei einem Fehler wird nichts geändert. Der Stand vorher
  bleibt in der Historie.
- **Alle Einträge:** Die Begrenzung auf 500 Zeilen entfällt; getestet mit über 5000 Dokumenten.
- **Logos und Mailbilder aussortieren:** Filter „nur mögliche Logos und Mailbilder“ (Bilder, die nur aus E-Mails
  stammen, bis zu einer wählbaren Größe, optional nur im Mailtext eingebettete). Gleiche Bilder sind ohnehin ein
  Dokument. Zusammen mit „alle Dokumente der Liste“ lassen sie sich mit einer Aktion als nicht relevant markieren.
- Neue Spalte „Quelle“ (NAS, E-Mail, E-Mail eingebettet).

## 0.3.1 (Paket- und Startkorrektur)

- **PDFs wurden nicht gelesen:** Die Startdatei baute die Laufzeit nur auf, wenn `runtime\python.exe` fehlte. Lag ein
  Ordner `runtime` aus einer älteren Version (ohne PDF-, Word- und Excel-Module) vor, wurde er nie ergänzt, und alle
  Dokumente endeten als Lesefehler. Jetzt prüft `Start_Steuerdokumente.bat` bei jedem Start per
  `python -m taxdocs.diagnostics`, ob alle Module vorhanden sind, und installiert fehlende aus `requirements.txt` nach.
- Die Oberfläche zeigt fehlende Module als rote Meldung auf jeder Seite, sperrt das Lesen (statt alle Dokumente als
  Lesefehler zu markieren) und hat im Dashboard einen „Systemstatus“ (Version, Module, Tesseract).
- GitHub Actions auf Node-24-Versionen gehoben (`checkout` v7, `setup-python` v7, `upload-artifact` v7,
  `action-gh-release` v3); die Warnung „Node.js 20 is deprecated“ entfällt.
- Neu: `Kurzanleitung.md` (auch als Seite „Anleitung“ in der Anwendung und im Paket).
- `.gitattributes`: Batch-Dateien werden mit Windows-Zeilenenden ausgeliefert (auch im „Download ZIP“).
- Rauchtest des Pakets prüft zusätzlich die Modulvollständigkeit.

## 0.3.0 (Phase 3, Klassifizierung)

- Regelbasierte Vorauswahl (lokal, ohne KI): 87 Standardregeln für alle 19 Kategorien samt Gegenindizien
  (Newsletter, Logos, Signaturbilder, private Fotos). Regeln suchen in Text, Dateiname, Ordnerpfad, E-Mail-Betreff,
  -Absender oder Aussteller; Treffer im Briefkopf zählen voll, weiter hinten im Text weniger. Mehrere Treffer werden
  zu einer Sicherheit je Kategorie verrechnet (Noisy-OR).
- Einstufung: *relevant*, *potenziell relevant* (Prüfung erforderlich), *vermutlich nicht relevant*, *nicht
  klassifiziert*. Nichts wird endgültig ausgeschlossen: Gegenindizien greifen nur ohne positives Signal; Dokumente ohne
  erkannten Text und Kategorien mit Abgrenzungsfrage (Anschaffungs-/Herstellungskosten, AfA) bleiben höchstens
  „potenziell relevant“; mehrdeutige Kategorien werden zur Prüfung markiert.
- Immobilien: eigene Stammdaten mit Erkennungsmerkmalen (Adresse mit Hausnummer, Kunden-/Vertragsnummer, IBAN,
  Stichwort, Ordnername, Aussteller). Zuordnung nur mit belastbarem Merkmal; der Aussteller allein genügt nie, bei
  mehreren ähnlich guten Treffern bleibt die Zuordnung offen. Schreibvarianten („Str.“/„Straße“) werden erkannt.
- Steuerjahr: Zahlungsdatum vor Leistungszeitraum (ein Jahr) vor Rechnungsdatum; das Dokumentdatum bleibt nur ein
  Vorschlag. Mehrjährige Zeiträume und Abweichungen werden markiert, nie geraten.
- Nachvollziehbarkeit: je Dokument Historie mit Regel, Begründung, Sicherheit, Zeitpunkt und Quelle (auto/manuell);
  ein neuer Eintrag entsteht nur, wenn sich das Ergebnis ändert.
- Manuelle Korrektur (Status, mehrere Zeilen Jahr/Kategorie/Immobilie, interner Kommentar), „Vorschlag übernehmen“,
  „nicht relevant“, Zurücksetzen auf automatisch, Sammelaktionen (übernehmen, nicht relevant, Immobilie, Jahr).
  Manuell geprüfte Dokumente werden von keinem Lauf mehr verändert.
- Oberfläche: Tab „Einstufung“ in der Dokumentansicht, erweiterte Filter (Steuerjahr, Kategorie, Immobilie,
  Prüfstatus, Zahlungsdatum, ohne Jahr/Immobilie), Seiten „Manuelle Prüfung“, „Immobilien“, „Regeln“ (Regeln
  bearbeiten, Schwellenwerte, Klassifizierung starten), Klassifizierung als Hintergrundauftrag mit Abbruch.
- Migration `0004_classification` (neue Spalten und Tabelle `property_keys`; bestehende Daten bleiben erhalten).
- Fix: Dokumentliste vertrug fehlende Daten nicht, wenn eine ganze Spalte leer war.
- Hibiscus-Integration (Phase 5) entfällt vorerst (Entscheidung 22.12.2026).

## 0.2.0 (Phase 2, Textextraktion)

- Textgewinnung: PDF (PyMuPDF; Seiten ohne Textebene werden per OCR gelesen), Bilder (OCR), DOCX (Absätze, Tabellen,
  Kopf-/Fußzeilen), XLSX, Text/CSV/HTML; Dateien ohne Endung werden am Inhalt erkannt. Weitere Typen lassen sich in
  `extraction/parsers.py` per `@register` ergänzen. Nicht lesbare, passwortgeschützte oder nicht unterstützte Dateien
  werden mit Grund protokolliert und stoppen den Lauf nicht.
- OCR über das Tesseract-Programm (Sprache `deu+eng`, Rückfall auf vorhandene Sprachen); fehlt Tesseract, bleiben
  betroffene Dokumente als „OCR nicht verfügbar“ stehen und können später erneut versucht werden.
- Vor dem Lesen wird der Hash der Datei mit dem erfassten Hash verglichen; eine inzwischen veränderte oder nicht
  erreichbare Datei wird gemeldet statt falsch gelesen.
- Metadatenerkennung (regelbasiert, mit Herkunft je Feld): Dokument-, Rechnungs- und Zahlungsdatum,
  Leistungszeitraum, Aussteller, Empfänger, Rechnungsnummer, Betrag mit Währung, Dokumentart; das Dateinamen-Muster
  `JJ-MM-TT Absender – Betreff` hat Vorrang, E-Mail-Datum und Absender dienen als Rückfall. Beträge werden nur mit
  Bezeichnung (Gesamtbetrag, Summe …) übernommen, nie geraten.
- Manuelle Korrekturen an Metadaten (`document_overrides`) überstehen jedes erneute Lesen.
- Hintergrundaufträge mit Fortschritt und Abbruch (NAS-Scan, MBOX-Import, Texterkennung); es läuft immer nur einer.
  Die bisherige Warnung „während des Scans nichts anklicken“ entfällt.
- Oberfläche: Dokumentenübersicht mit Filtern (Dateityp, Dokumentart, Lesestatus, Dokumentdatum, Einstufung),
  Detailansicht mit Vorschau (PDF-Seiten, Bilder), Metadaten und Korrekturformular, erkanntem Text, Fundorten.
- Migration `0003_extraction`: neue Spalten an `documents`, `emails.sender_name`, Tabellen `document_overrides`,
  `processing_runs`, `processing_errors`.
- CI: Tesseract unter Linux installiert (OCR-Tests laufen dort, unter Windows werden sie übersprungen); der Build des
  Windows-Pakets führt einen Rauchtest mit der mitgelieferten Python-Laufzeit und dem mitgelieferten Tesseract aus.

## 0.1.1 (Phase 1, Strukturkorrektur)

- Ordnerstruktur wiederhergestellt (die Dateien lagen flach im Hauptordner; `.gitignore` hieß `download`).
- Migration `0002_email_duplicates`: E-Mails mit gleicher Message-ID aber anderen Rohbytes (z. B. andere
  X-Gmail-Labels) werden als Dublette markiert und weiterhin erfasst; Dashboard-Zähler ergänzt.
- Scan und MBOX-Import markieren einen abgebrochenen Lauf (z. B. Klick während des Scans) als `cancelled` statt ihn
  auf `running` stehen zu lassen.
- Tests: 25 (vorher 17), darunter Upgrade von Schema 1 auf 2, Abbruch, Sonderzeichen und ein Headless-Test der
  Oberfläche.
- CI: ruff mit fester Regelauswahl; Läufe nur für Pull Requests und `main`; Paket-Artefakt nur 1 Tag aufbewahrt.

## 0.1.0 (Phase 1)

- SQLite-Schema mit Migrationen, NAS-Scanner, MBOX-Import, SHA-256-Deduplizierung, Dokumentenübersicht,
  Fehlerprotokoll, portables Windows-Paket.
