# Roadmap

- [x] **Phase 1 – Grundgerüst und Datenimport:** Projektstruktur, SQLite + Migrationen, NAS-Scanner, MBOX-Import,
  Metadaten, SHA-256-Deduplizierung, Dokumentenübersicht, Dashboard, Fehlerprotokoll, Tests, portables Windows-Paket.
  Offen bis zur Abnahme: Test des Pakets und der Startdateien auf Windows 11, Test mit einem echten NAS-Pfad und einer
  echten MBOX-Datei durch den Anwender.
- [ ] **Phase 2 – Textextraktion:** PDF (PyMuPDF), OCR (Tesseract, im Paket vorbereitet), DOCX, XLSX, Anhänge,
  Fehlerprotokollierung, Dokumentenvorschau, Metadatenerkennung.
- [ ] **Phase 3 – Klassifizierung:** Kategorien, konfigurierbares Regelwerk, Immobilien, Steuerjahre,
  manuelle Korrekturen, Historie, Schnellprüfung.
- [ ] **Phase 4 – Export:** Excel für den Steuerberater (ohne Pfade, Kommentare, Konfidenz), ZIP-Struktur,
  Prüfverzeichnis für unklare Zuordnungen.
- [ ] **Phase 5 – Hibiscus:** CSV, MT940, CAMT.053 (Schema bereits vorbereitet).
