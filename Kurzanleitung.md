# Kurzanleitung: Steuerdokumente (lokal)

Die Anwendung sammelt Dokumente aus einem Ordner (NAS) und einer E-Mail-Datei (Gmail-MBOX), liest den Text, schlägt
Kategorie, Immobilie und Steuerjahr vor und lässt dich alles prüfen. **Sie erstellt keine Steuererklärung** und
verändert deine Originale nie. Alles läuft lokal, ohne KI und ohne Internet (außer beim allerersten Einrichten).

## 1. Starten

1. Paket entpacken (z. B. nach `C:\Steuerdokumente`) und `Start_Steuerdokumente.bat` doppelklicken.
2. Der Browser öffnet `http://127.0.0.1:8501`. Beim allerersten Start aus dem GitHub-ZIP wird einmalig eine Laufzeit
   heruntergeladen (einige Minuten, Internet nötig).
3. Beenden: in der Anwendung links „Anwendung beenden“.
4. **Update über einen vorhandenen Ordner:** Die Startdatei prüft bei jedem Start, ob alle Module da sind, und
   installiert fehlende automatisch nach (Internet nötig). Fehlt etwas, siehst du oben eine rote Meldung.

## 2. Ablauf in sechs Schritten

| Schritt | Wo | Was du tust | Was passiert |
|---|---|---|---|
| 1 | Datenquellen | NAS-Ordner wählen, „Ordnerstruktur einlesen“, Ordner auswählen (z. B. „Nur dieses Jahr auswählen“), „NAS-Scan starten“; MBOX wählen, „MBOX einlesen“ | Nur die gewählten Ordner werden erfasst (Hash, Dubletten). Noch kein Inhalt gelesen. |
| 2 | Datenquellen | „Offene Dokumente lesen“ | Text aus PDF, Word, Excel, Bildern (OCR) wird gelesen; Datum, Betrag, Aussteller, Zeitraum werden erkannt. |
| 3 | Immobilien | Jede Immobilie mit Kurzname, Anschrift (Straße + Hausnummer) und Merkmalen anlegen | Nur damit kann eine Immobilie sicher zugeordnet werden. |
| 4 | Datenquellen oder Regeln | „Noch nicht eingestufte Dokumente einstufen“ | **Hier erst** erfolgt die automatische Zuordnung (Kategorie, Immobilie, Steuerjahr) als Vorschlag. |
| 5 | Manuelle Prüfung | Warteschlange abarbeiten: übernehmen, korrigieren oder „nicht relevant“ | Deine Entscheidung gilt als „manuell geprüft“ und wird nie mehr automatisch überschrieben. |
| 6 | Dokumente | Filter, Zeilen anklicken, Sammelaktionen (siehe unten) | Kontrolle; Export für den Steuerberater folgt in Phase 4 (noch nicht vorhanden). |

Jeder Schritt läuft im Hintergrund mit Fortschrittsanzeige und kann abgebrochen werden; ein neuer Lauf macht dort weiter,
wo der letzte aufgehört hat.

### Mit dem laufenden Jahr anfangen (Ordnerauswahl)

- Unter „Datenquellen“ den Startpfad des NAS wählen und **„Ordnerstruktur einlesen“**. Das dauert nur kurz, denn es
  zählt bloß Ordner und Dateien. Danach steht die Ordnerstruktur als Tabelle mit Haken da.
- **„Nur dieses Jahr auswählen“** wählt alle Ordner mit dem Jahr (voreingestellt: das laufende) im Pfad aus, samt
  Unterordnern. Mit **„Dieses Jahr dazunehmen“** und einem anderen Jahr im Auswahlfeld kommen später weitere Jahre dazu.
  Einzelne Ordner lassen sich in der Tabelle an- und abhaken; **„Alle auswählen“** und **„Alle abwählen“** gelten für alle.
- **„NAS-Scan starten“** liest dann nur die Dateien direkt in den ausgewählten Ordnern. Nach neuen Ordnern auf dem NAS
  „Ordnerstruktur neu einlesen“; neue Ordner sind nie von selbst ausgewählt.
- Solange die Auswahl gilt (Schalter darunter), lesen und stufen die Schritte 2 und 4 nur Dokumente aus ausgewählten
  Ordnern und alle E-Mail-Anhänge ein. Die Dokumentenseite (standardmäßig), „Manuelle Prüfung“ und die
  Dokumentzahlen im Dashboard zeigen ebenfalls nur diese. Schon Erfasstes aus
  anderen Ordnern bleibt gespeichert und wird nicht gelöscht; im Feld „Ordnerauswahl“ der Dokumentenseite siehst du es
  mit „alle erfassten Dokumente“ trotzdem.

### Die Seite „Dokumente“

- **Alle** Dokumente stehen in der Tabelle (keine Begrenzung). Spaltenköpfe sortieren, mit Strg+F suchst du in der
  Tabelle; darüber filterst du nach Name, Quelle, Typ, Einstufung, Datum, Jahr, Kategorie, Immobilie.
- **Quelle (NAS oder Mailbox):** Der Filter „Quelle“ trennt Dokumente aus dem NAS-Ordner von E-Mail-Anhängen. Liegt
  dieselbe Datei an beiden Orten, ist es **ein** Dokument mit zwei Fundorten: „NAS“ und „E-Mail“ zeigen alles, was dort
  (auch) liegt, „nur NAS“, „nur E-Mail“ und „in beiden“ trennen scharf. Die Spalte „Quelle“ zeigt es je Zeile.
- **Ein Dokument ansehen:** irgendwo in die Zeile klicken (kein Häkchen nötig). Die Zeile wird gelb hinterlegt, die
  Details erscheinen unter der Tabelle.
- **Mehrere Dokumente bearbeiten:** die Kästchen ganz links anhaken (nur dafür sind sie da), dann unter der Tabelle „Sammelaktionen“. Dort kannst
  du Vorschläge übernehmen, als nicht relevant markieren, zurücksetzen oder alle einer Kategorie mit Steuerjahr und
  Immobilie zuordnen. Mit „alle Dokumente der Liste“ gilt die Aktion für alles, was die Filter gerade zeigen (Bestätigung
  nötig). Der Stand vorher bleibt in der Historie, „Zurücksetzen“ macht eine Sammelaktion rückgängig.
- **Logos und Signaturbilder aussortieren:** „Logos und Mailbilder aussortieren“ aufklappen, Häkchen setzen. Die Liste
  zeigt nur kleine Bilder, die ausschließlich aus E-Mails stammen (Größe einstellbar). Kurz prüfen, dann
  „alle Dokumente der Liste“ → „Als nicht relevant markieren“. Nichts wird gelöscht.
- **Logos gar nicht erst lesen:** Kleine Bilder (bis 50 KB) und im Mailtext eingebettete (bis 300 KB), die nur aus
  E-Mails stammen, bekommen keine Texterkennung (spart bei vielen Mails viel Zeit) und werden beim Einstufen vorläufig
  als „vermutlich nicht relevant“ markiert, wenn ihr Dateiname keinen steuerlichen Hinweis enthält. Betreff und
  Absender der Mail zählen für das Bild nicht. Einstellbar unter „Regeln“ → „Logos und Mailbilder“. Schon
  eingestufte Dokumente: „Alle neu einstufen“.

## 3. Wann erfolgt die automatische Zuordnung?

- **Nie von selbst.** Weder der Scan noch das Lesen stuft ein. Die Einstufung startet nur auf deinen Knopfdruck
  (Schritt 4) und nur für Dokumente, deren Text schon gelesen ist.
- **Neue Dokumente:** Nach jedem weiteren Scan/Import erneut Schritt 2, dann „Noch nicht eingestufte …“ (Schritt 4).
- **Regeln, Schwellenwerte oder Immobilien geändert:** unter „Regeln“ „Alle neu einstufen“. Manuell geprüfte Dokumente
  bleiben dabei unverändert.
- **Was ein Vorschlag bedeutet:**
  - *Steuerlich relevant* – klare Treffer, Kategorie eindeutig. Trotzdem nur ein Vorschlag.
  - *Potenziell relevant* – Prüfung erforderlich (unsichere Kategorie, Immobilie oder Jahr offen, Anschaffungs-/Herstellungskosten
    und Abschreibung immer, Dokumente ohne lesbaren Text).
  - *Vermutlich nicht relevant* – nur bei eindeutigen Gegenindizien (Newsletter, Logos, Signaturbilder) und ohne jedes
    positive Signal. Auch kleine oder eingebettete Bilder, die nur aus E-Mails stammen und im Dateinamen keinen
    steuerlichen Hinweis haben. Wird nie gelöscht und ist jederzeit änderbar.
  - *Nicht klassifiziert* – nichts Verwertbares gefunden.
- **Steuerjahr:** aus Zahlungsdatum, sonst Leistungszeitraum (nur ein Jahr), sonst Rechnungsdatum. Das Dokumentdatum
  allein setzt nie ein Jahr, mehrjährige Zeiträume bleiben offen.
- **Immobilie:** nur bei belastbarem Merkmal (Adresse mit Hausnummer, Kunden- oder Vertragsnummer, IBAN, Stichwort).
  Der Aussteller allein genügt nie; bei zwei ähnlich guten Treffern bleibt es offen.

## 4. Muss das Programm „angelernt“ werden?

**Nein, es lernt nicht.** Es arbeitet mit festen Regeln (87 Standardregeln für 19 Kategorien), keine KI, kein
Trainieren. Es ist sofort einsetzbar; die Qualität hängt davon ab, wie gut die Regeln zu *deinen* Unterlagen passen.
Deine Korrekturen werden nicht automatisch zu neuen Regeln. Einrichten statt Anlernen:

1. **Immobilien anlegen** (einmalig, je Immobilie ein paar Minuten): Anschrift, Kunden-/Vertragsnummern der Versorger und
   Verwaltung, IBAN, Stichwort. Je mehr belastbare Merkmale, desto mehr Zuordnungen laufen von selbst.
2. **Stichprobe:** Zuerst nur einen kleinen Teil einlesen und einstufen (z. B. ein Jahr) und die Vorschläge prüfen.
3. **Regeln nachschärfen:** Wo Dokumente falsch oder gar nicht erkannt werden, unter „Regeln“ eine eigene Regel mit einem
   typischen Wort aus dem Dokument anlegen, dann „Alle neu einstufen“.
4. Erst dann den gesamten Bestand einlesen.

Wie viele Runden nötig sind, lässt sich vorab nicht sagen: Die Standardregeln sind an echten Unterlagen noch nicht
erprobt. Erfahrungswerte entstehen erst mit deiner ersten Stichprobe.

## 5. Wenn etwas nicht klappt

- **Rote Meldung „Python-Module fehlen“ / PDFs werden nicht gelesen:** Programm beenden, `Start_Steuerdokumente.bat`
  neu starten (installiert fehlende Module, Internet nötig). Hilft das nicht: Ordner `runtime` löschen und neu starten.
  Unter „Dashboard → Systemstatus“ siehst du, welche Module vorhanden sind.
- **Gescannte PDFs oder Bilder bleiben ohne Text:** Tesseract (OCR) fehlt. Im fertigen Paket ist es enthalten, beim
  Start aus dem GitHub-ZIP nicht. Betroffene Dokumente können später mit „Fehlgeschlagene erneut versuchen“ gelesen werden.
- **Einzelne Dokumente schlagen fehl:** „Fehlerprotokoll“ zeigt Dokument und Grund (nie den Inhalt). Der Lauf geht weiter.
- **Lange Läufe:** OCR ist viel langsamer als das Lesen von Text-PDFs. Der Lauf kann jederzeit abgebrochen und später
  fortgesetzt werden.

## 6. Was die Anwendung nicht tut

Sie ändert, verschiebt oder löscht keine Originaldateien, sendet nichts ins Internet und ersetzt keine steuerliche
Beurteilung. Die Zuordnung ist ein Vorschlag, den du bestätigst.
