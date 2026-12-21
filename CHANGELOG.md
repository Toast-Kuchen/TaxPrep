# Changelog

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
