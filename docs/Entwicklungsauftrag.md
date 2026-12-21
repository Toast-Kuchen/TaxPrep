# Entwicklungsauftrag (Originaltext)

Ursprünglicher Auftrag des Eigentümers, unverändert. Maßgeblich für Umfang und Phasen; Stand der Umsetzung: [ROADMAP.md](../ROADMAP.md).

---

Entwicklungsauftrag: Lokale Steuerdokumentenverwaltung für private Einkommensteuer und Vermietung

1. Projektziel

Entwickle eine lokal auf Windows 11 ausführbare Anwendung zur automatisierten Erfassung, Analyse, Klassifizierung und Aufbereitung steuerrelevanter Dokumente für die private Einkommensteuererklärung.

Die Anwendung soll sämtliche Dokumente aus einer vorhandenen NAS-Ordnerstruktur sowie einer lokal gespeicherten Gmail-MBOX-Datei erfassen.

Ziel ist ausdrücklich nicht die automatische Erstellung einer Steuererklärung. Die Anwendung soll eine möglichst vollständige, nachvollziehbare Vorauswahl steuerlich relevanter Unterlagen erstellen. Der Anwender prüft und korrigiert die Ergebnisse anschließend manuell. Die finale steuerliche Beurteilung und Steuererklärung erfolgen durch einen Steuerberater.

Das Projekt soll zunächst ohne KI, Machine Learning oder externe KI-Dienste umgesetzt werden.

2. Grundlegende Rahmenbedingungen

Zielplattform

* Windows 11
* Lokale Ausführung auf einem PC oder Laptop
* Keine Cloud-Infrastruktur
* Kein dauerhaft benötigter Server
* Zugriff über eine lokale Benutzeroberfläche im Browser
* Start und Beendigung über eine einfache Startdatei bzw. Desktop-Verknüpfung

Technologiepräferenz

* Python
* SQLite
* Streamlit für die Benutzeroberfläche
* PyMuPDF für PDF-Verarbeitung
* Tesseract OCR für Bild- und Scanverarbeitung
* python-docx und openpyxl für Office-Dokumente
* pytest für automatisierte Tests

Die Technologieauswahl darf angepasst werden, wenn es dafür nachvollziehbare technische Gründe gibt. Die Anwendung muss aber vollständig lokal und wartbar bleiben.

3. Datenquellen

3.1 NAS-Dokumentenbestand

Eine Synology NAS ist als Windows-Netzlaufwerk eingebunden.

Anforderungen:

* Konfigurierbarer Startpfad.
* Rekursive Erfassung aller Unterordner.
* Vollständige Erfassung sämtlicher Dateien.
* Keine Beschränkung auf bestimmte Ordnernamen oder Dateitypen.
* Erfassung auch von Dokumenten, die zunächst nicht steuerlich relevant erscheinen.
* Originaldateien niemals verändern, verschieben oder löschen.
* Speicherung des vollständigen ursprünglichen Dateipfades in der lokalen Datenbank.
* Fehlerhafte oder nicht lesbare Dateien protokollieren und trotzdem den restlichen Scan fortsetzen.

Unterstützte Dateitypen:

* PDF
* JPG / JPEG
* PNG
* DOCX
* XLSX
* Weitere Formate nach Möglichkeit über erweiterbare Parser.

3.2 Gmail-MBOX

Die E-Mails werden zuvor lokal aus Gmail exportiert.

Anforderungen:

* MBOX-Datei über einen Dateiauswahldialog auswählen.
* Keine direkte Gmail-API-Anbindung in Version 1.
* Nachrichten vollständig einlesen.
* Absender, Empfänger, Datum, Betreff und Nachrichtentext erfassen.
* Anhänge separat extrahieren und analysieren.
* Eingebettete Bilder und relevante Dokumentanhänge berücksichtigen.
* E-Mail und Anhang als zusammengehörige Elemente speichern.
* Nachrichten und Anhänge mit Hashwerten identifizieren.
* Mehrfache Nachrichten und Anhänge erkennen.
* Referenz auf die ursprüngliche E-Mail erhalten.

Die MBOX-Datei darf nicht verändert werden.

3.3 Hibiscus / Jameica

Eine spätere Integration der Banking- und Finanzbuchhaltungssoftware Hibiscus (Jameica) ist vorgesehen.

Diese Integration gehört ausdrücklich nicht zum MVP.

Das Datenmodell soll aber bereits eine spätere Erweiterung um folgende Informationen ermöglichen:

* Kontobewegungen
* Buchungsdatum
* Wertstellungsdatum
* Betrag
* Verwendungszweck
* Zahlungspartner
* Konto
* Zuordnung zu einer Immobilie
* Verknüpfung mit Dokumenten

Spätere Importmöglichkeiten:

* CSV
* MT940
* CAMT.053

Keine direkte Manipulation der Hibiscus-Datenbank.

Ziel der späteren Integration ist insbesondere die Verknüpfung von Rechnungen mit tatsächlichen Zahlungen sowie die Plausibilisierung von Mieteinnahmen und Immobilienausgaben.

4. Dokumentenverarbeitung

Für jedes Dokument sollen folgende Informationen extrahiert werden:

* Dateiname
* Ursprünglicher Dateipfad
* Dateityp
* Dateigröße
* SHA-256-Hash
* Dokumentdatum, sofern erkennbar
* Rechnungsdatum, sofern erkennbar
* Leistungszeitraum, sofern erkennbar
* Zahlungsdatum, sofern erkennbar
* Rechnungssteller bzw. Absender
* Empfänger
* Rechnungsnummer, sofern vorhanden
* Betrag und Währung, sofern erkennbar
* Extrahierter Text
* Zugeordnete E-Mail, falls vorhanden

Die Textextraktion soll möglichst unabhängig vom Dateityp funktionieren.

Bei PDFs zunächst direkte Textextraktion versuchen. Falls kein brauchbarer Text vorhanden ist, OCR einsetzen.

Bei Bilddateien grundsätzlich OCR verwenden.

Die Verarbeitung muss fehlerrobust sein. Einzelne fehlerhafte Dokumente dürfen nicht den gesamten Scan abbrechen.

5. Duplikaterkennung

Dokumente können sowohl auf dem NAS als auch als E-Mail-Anhang vorhanden sein.

Anforderungen:

* SHA-256-basierte Erkennung identischer Dateien.
* Dokumente nicht mehrfach physisch speichern.
* Mehrere Fundorte eines Dokuments dokumentieren.
* E-Mail-Zusammenhänge erhalten.
* Ähnliche Dokumente nicht automatisch als identisch behandeln.
* Eine spätere Erkennung inhaltlich ähnlicher, aber technisch unterschiedlicher Dokumente ermöglichen.

6. Steuerliche Klassifizierung

Die Anwendung soll regelbasiert arbeiten.

Keine KI, keine externen APIs und keine automatischen Cloud-Dienste.

Jedes Dokument erhält eine vorläufige Klassifizierung:

1. Steuerlich relevant
2. Potenziell steuerlich relevant – manuelle Prüfung erforderlich
3. Vermutlich nicht relevant
4. Noch nicht klassifiziert

Jede Klassifizierung muss nachvollziehbar sein.

Speichere:

* erkannte Kategorie,
* verwendete Regel,
* Begründung,
* Konfidenz bzw. Sicherheit der Zuordnung,
* Zeitpunkt der Klassifizierung,
* manuelle Korrekturen.

Die Klassifizierungsregeln müssen konfigurierbar und erweiterbar sein.

6.1 Private Einkommensteuer

Mindestens folgende Kategorien vorsehen:

* Arbeitslohn und Werbungskosten
* Versicherungen und Vorsorgeaufwendungen
* Handwerkerleistungen
* Haushaltsnahe Dienstleistungen
* Außergewöhnliche Belastungen
* Spenden
* Kinderbetreuung und Ausbildung
* Weitere steuerlich relevante Aufwendungen und Einnahmen

6.2 Vermietung und Verpachtung

Mindestens folgende Kategorien vorsehen:

* Mieteinnahmen
* Nebenkosteneinnahmen
* Hausverwaltung
* Reparaturen und Instandhaltung
* Versicherungen
* Grundsteuer
* Finanzierungskosten und Darlehenszinsen
* Sonstige Betriebskosten
* Weitere Werbungskosten
* Anschaffungs- und Herstellungskosten
* Abschreibungsrelevante Dokumente

Die steuerliche Behandlung darf nicht allein aus dem Dokumenttyp abgeleitet werden. Insbesondere bei Anschaffungs- und Herstellungskosten sowie Abschreibungen muss die Anwendung auf die notwendige Prüfung hinweisen.

6.3 Mehrere Immobilien

Es müssen beliebig viele Immobilien angelegt und verwaltet werden können.

Für jede Immobilie sollen Stammdaten hinterlegt werden können:

* Interne Bezeichnung
* Adresse
* Optional weitere Identifikationsmerkmale

Jedes relevante Dokument kann einer Immobilie zugeordnet werden.

Die Zuordnung soll regelbasiert unterstützt werden, beispielsweise anhand von:

* Adresse
* Hausverwaltung
* Rechnungsaussteller
* Kundennummer
* Vertragsnummer
* bekannten Kontoverbindungen

Bei nicht eindeutiger Zuordnung muss eine manuelle Prüfung möglich sein.

Eine Immobilie darf niemals automatisch mit hoher Sicherheit zugeordnet werden, wenn die Datenlage nicht ausreichend ist.

7. Steuerjahre und historische Dokumente

Ein zentraler Punkt ist die Trennung zwischen Dokumentdatum und steuerlicher Zuordnung.

Die Anwendung soll sämtliche verfügbaren Dokumente erfassen können, auch wenn sie aus früheren Jahren stammen.

Ein Dokument kann einem anderen Steuerjahr als seinem Dokumentdatum zugeordnet werden.

Ein Dokument kann bei Bedarf mehreren Steuerjahren zugeordnet werden.

Beispielsweise:

* Eine Rechnung aus 2023 wird erst 2024 bezahlt.
* Ein Darlehensvertrag ist für mehrere Jahre relevant.
* Ein Anschaffungsbeleg ist Grundlage für eine mehrjährige Abschreibung.

Daher müssen Dokumente und steuerliche Zuordnungen getrennt gespeichert werden.

Die Anwendung darf keine steuerliche Jahreszuordnung erzwingen, wenn diese nicht eindeutig feststellbar ist.

8. Datenbank

SQLite als lokale Datenbank.

Das Datenbankschema sollte mindestens folgende logische Tabellen enthalten:

* documents
* document_locations
* emails
* email_attachments
* properties
* tax_categories
* tax_years
* document_tax_assignments
* classification_rules
* classification_history
* transactions (für spätere Hibiscus-Integration)
* document_transaction_links (für spätere Hibiscus-Integration)
* scan_runs
* application_settings

Die Datenbank muss über Migrationen erweiterbar sein.

Originaldokumente sollen nicht in die SQLite-Datenbank eingebettet werden. Die Datenbank speichert Referenzen und Analyseergebnisse.

Manuelle Korrekturen müssen dauerhaft gespeichert werden und dürfen bei erneuten Scans nicht überschrieben werden.

9. Benutzeroberfläche

Die Anwendung soll eine übersichtliche lokale Benutzeroberfläche erhalten.

Dashboard

Anzeigen:

* Anzahl erfasster Dokumente
* Anzahl steuerlich relevanter Dokumente
* Anzahl noch zu prüfender Dokumente
* Anzahl nicht relevanter Dokumente
* Anzahl erkannter Duplikate
* Anzahl Dokumente ohne eindeutige Immobilienzuordnung

Datenquellen

Möglichkeiten:

* NAS-Verzeichnispfad auswählen
* MBOX-Datei auswählen
* Scan starten
* Scanstatus und Fortschritt anzeigen
* Fehlerprotokoll anzeigen

Dokumentenübersicht

Filtermöglichkeiten:

* Steuerjahr
* Steuerliche Kategorie
* Immobilie
* Dokumenttyp
* Klassifizierungsstatus
* Dokumentdatum
* Zahlungsdatum
* Manuell geprüft / ungeprüft

Für jedes Dokument:

* Dokumentvorschau
* Originaldatei öffnen
* erkannte Metadaten anzeigen
* steuerliche Einstufung anzeigen
* Einstufung korrigieren
* Immobilie zuordnen
* Steuerjahr korrigieren
* internen Kommentar hinzufügen

Der interne NAS-Dateipfad darf in der Benutzeroberfläche angezeigt werden.

Manuelle Prüfung

Eine einfache Möglichkeit zur schnellen Bearbeitung mehrerer Dokumente vorsehen.

Insbesondere Dokumente mit unklarer Klassifizierung oder unklarer Immobilienzuordnung sollen schnell abgearbeitet werden können.

10. Export

Zwei Exportbestandteile:

10.1 Excel-Datei

Eine übersichtliche Excel-Datei für den Steuerberater.

Spalten:

* Dokumentname
* Steuerjahr
* Dokumentdatum
* Zahlungsdatum, sofern bekannt
* Kategorie
* Immobilie
* Rechnungssteller / Zahlungspartner
* Betrag
* Währung
* Optional kurze Beschreibung

WICHTIG:

Der ursprüngliche NAS-Pfad und interne Dateispeicherort dürfen NICHT in den Steuerberaterexport gelangen.

Auch interne Kommentare und Konfidenzwerte sollen nicht exportiert werden.

10.2 ZIP-Datei

Die geprüften Originaldokumente sollen in einer strukturierten Ordnerstruktur exportiert werden.

Beispiel:

Steuerberater_2024/

* 01_Einkommensteuer/
    * Werbungskosten/
    * Versicherungen/
    * Handwerker/
    * Sonstiges/
* 02_Vermietung/
    * Objekt_A/
        * Einnahmen/
        * Reparaturen/
        * Versicherungen/
        * Finanzierung/
    * Objekt_B/
    * Objekt_C/

Dokumente ohne eindeutige Zuordnung dürfen nicht stillschweigend weggelassen werden. Sie sollen in einem separaten Prüfverzeichnis erscheinen oder vor dem Export eine Warnung auslösen.

11. Datenschutz und Sicherheit

Eine zwingende Kernanforderung:

Die Anwendung muss vollständig lokal funktionieren.

* Keine externen KI-Dienste.
* Keine Cloud-Speicherung.
* Keine Telemetrie.
* Keine Übertragung von Dokumenteninhalten.
* Keine automatischen Uploads.
* Keine externen OCR-Dienste.
* Keine unnötigen Internetverbindungen zur Laufzeit.
* Lokale Speicherung aller Analyseergebnisse.
* Keine persönlichen Steuerunterlagen im GitHub-Repository.

Die Anwendung sollte ausschließlich auf localhost erreichbar sein und nicht standardmäßig im Netzwerk freigegeben werden.

Alle temporären Dateien und extrahierten Anhänge müssen kontrolliert und nachvollziehbar verwaltet werden.

Sensible Informationen dürfen nicht in Logs oder Fehlermeldungen ausgegeben werden.

12. Entwicklungsphasen

Die Umsetzung soll inkrementell erfolgen.

Phase 1 – Grundgerüst und Datenimport

* GitHub-Repository einrichten.
* Projektstruktur aufbauen.
* Python-Umgebung definieren.
* SQLite-Datenbank integrieren.
* NAS-Pfad auswählen.
* Rekursiven Dateiscanner entwickeln.
* MBOX-Datei auswählen und einlesen.
* Metadaten erfassen.
* SHA-256-Deduplizierung implementieren.
* Erste Dokumentenübersicht erstellen.

Phase 2 – Textextraktion

* PDF-Verarbeitung.
* OCR für Bilder und gescannte PDFs.
* DOCX-Verarbeitung.
* XLSX-Verarbeitung.
* E-Mail-Anhänge verarbeiten.
* Fehlerprotokollierung.
* Dokumentenvorschau.

Phase 3 – Steuerliche Klassifizierung

* Kategorien implementieren.
* Regelwerk entwickeln.
* Immobilienverwaltung integrieren.
* Steuerjahreszuordnung ermöglichen.
* Manuelle Korrekturen implementieren.
* Klassifizierungshistorie speichern.

Phase 4 – Export

* Excel-Export.
* ZIP-Export.
* Sortierung nach Steuerjahr und Kategorie.
* Sortierung nach Immobilien.
* Ausschluss interner Dateipfade.
* Prüfung auf unvollständige Zuordnungen.

Phase 5 – Hibiscus-Integration

Noch nicht implementieren.

Lediglich die Datenbank und Schnittstellenarchitektur entsprechend vorbereiten.

Spätere Funktionalität:

* Import von Kontobewegungen.
* Zuordnung zu Dokumenten.
* Erkennung passender Beträge und Zahlungspartner.
* Plausibilitätsprüfung.
* Zuordnung zu Immobilien.
* Berücksichtigung von Zahlungs- und Wertstellungsdatum.

13. Qualitätsanforderungen und Abnahmekriterien

Die Anwendung gilt für das MVP als funktionsfähig, wenn:

1. Ein beliebiges NAS-Verzeichnis vollständig rekursiv eingelesen werden kann.
2. Eine lokale MBOX-Datei erfolgreich verarbeitet werden kann.
3. E-Mail-Anhänge separat erfasst werden.
4. PDFs, Bilder und Office-Dokumente verarbeitet werden können.
5. Dokumente anhand ihrer Hashwerte dedupliziert werden.
6. Die Originaldokumente unverändert bleiben.
7. Dokumente einer steuerlichen Kategorie zugeordnet werden können.
8. Mehrere Immobilien verwaltet werden können.
9. Steuerjahre unabhängig vom Dokumentdatum zugeordnet werden können.
10. Manuelle Korrekturen dauerhaft erhalten bleiben.
11. Eine Excel-Übersicht erstellt werden kann.
12. Ein ZIP-Export mit Originaldokumenten erstellt werden kann.
13. Keine internen NAS-Pfade im Steuerberaterexport erscheinen.
14. Die Anwendung ohne Internetverbindung nach Installation funktioniert.
15. Die Anwendung unter Windows 11 zuverlässig gestartet und beendet werden kann.

Automatisierte Tests mit synthetischen Beispieldokumenten sind für alle wesentlichen Funktionen vorzusehen.

14. Anforderungen an die Zusammenarbeit und GitHub

Du agierst als Softwareentwickler und übernimmst die schrittweise Umsetzung des Projekts.

Wenn du Zugriff auf GitHub hast:

1. Erstelle ein neues privates Repository.
2. Verwende einen passenden Projektnamen, beispielsweise local-tax-document-manager.
3. Lege eine nachvollziehbare Projektstruktur an.
4. Erstelle eine README.md mit Installations- und Bedienungsanleitung.
5. Erstelle eine ARCHITECTURE.md mit der technischen Architektur.
6. Erstelle eine ROADMAP.md mit den Entwicklungsphasen.
7. Verwende Git-Commits für logisch abgeschlossene Entwicklungsschritte.
8. Richte automatisierte Tests und GitHub Actions für die Codequalität ein.
9. Verwende keine echten persönlichen Dokumente oder Zugangsdaten.
10. Stelle eine .gitignore bereit, die Datenbanken, Dokumente, Exporte, temporäre Dateien und lokale Konfigurationen ausschließt.

Falls du keinen direkten GitHub-Zugriff hast, erstelle ein vollständiges lokales Projekt, das anschließend in ein GitHub-Repository übernommen werden kann.

Arbeite nicht ausschließlich konzeptionell, sondern implementiere tatsächlich lauffähigen Code.

15. Arbeitsweise

WICHTIG: Beginne nicht damit, alle Entwicklungsphasen gleichzeitig umzusetzen.

Arbeite in überschaubaren Schritten.

Zunächst:

* Architektur überprüfen.
* Projektstruktur erstellen.
* Datenbankschema entwerfen.
* Phase 1 implementieren.
* Tests schreiben und ausführen.
* Ergebnis dokumentieren.

Nach Abschluss von Phase 1 eine Zusammenfassung liefern mit:

* Implementierten Funktionen.
* Projektstruktur.
* Installationsanleitung.
* Testergebnissen.
* Bekannten Einschränkungen.
* Offenen Punkten.

Erst danach Phase 2 beginnen.

Wenn technische oder fachliche Unklarheiten auftreten, stelle gezielte Rückfragen, statt eigenmächtig kritische Annahmen zu treffen.

16. Leitprinzip des Projekts

Die Software ist ein lokales Hilfsmittel zur Vorbereitung einer privaten Einkommensteuererklärung einschließlich Vermietung und Verpachtung.

Vollständige Erfassung, nachvollziehbare Klassifizierung, manuelle Kontrolle und Datenschutz haben Vorrang vor maximaler Automatisierung.

Es darf kein Dokument allein aufgrund einer unsicheren automatischen Einstufung endgültig ausgeschlossen werden.

Die Anwendung soll den Steuerberater unterstützen, nicht dessen steuerliche Beurteilung ersetzen.