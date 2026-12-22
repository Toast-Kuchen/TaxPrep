# Roadmap

- [x] **Phase 1 – Grundgerüst und Datenimport:** Projektstruktur, SQLite + Migrationen, NAS-Scanner, MBOX-Import,
  Metadaten, SHA-256-Deduplizierung, Dokumentenübersicht, Dashboard, Fehlerprotokoll, Tests, portables Windows-Paket.
  Offen bis zur Abnahme: Test des Pakets und der Startdateien auf Windows 11, Test mit einem echten NAS-Pfad und einer
  echten MBOX-Datei durch den Anwender.
- [x] **Phase 2 – Textextraktion:** PDF (PyMuPDF), OCR (Tesseract), DOCX, XLSX, Anhänge, Fehlerprotokollierung,
  Dokumentenvorschau, Metadatenerkennung, Hintergrundaufträge. Offen bis zur Abnahme: Test mit echten Dokumenten
  (insbesondere Scan-Qualität der OCR) durch den Anwender.
- [x] **Phase 3 – Klassifizierung:** 19 Kategorien, konfigurierbares Regelwerk (87 Standardregeln, eigene Regeln,
  Schwellenwerte), Immobilien mit Erkennungsmerkmalen, Steuerjahr-Vorschlag, manuelle Korrekturen und Sammelaktionen,
  Historie mit Begründung, Prüfwarteschlange. Offen bis zur Abnahme: Test mit echten Dokumenten durch den Anwender
  (Trefferqualität der Standardregeln, Immobilien-Merkmale).
- [ ] **Phase 4 – Export:** Excel für den Steuerberater (ohne Pfade, Kommentare, Konfidenz), ZIP-Struktur,
  Prüfverzeichnis für unklare Zuordnungen.
- [ ] **Phase 5 – Hibiscus:** entfällt vorerst (Entscheidung 22.12.2026: keine Hibiscus-Integration). Die Tabellen
  `transactions` und `document_transaction_links` bleiben unbenutzt im Schema.
