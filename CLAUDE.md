# CLAUDE.md – Regeln für dieses Repository

Gilt zusätzlich zu den Arbeitsregeln des Eigentümers (Projektdokument „Master“, nicht Teil dieses Repos).

- **Nur Code und erfundene Beispieldaten.** Keine echten Dokumente, Beträge, Namen, Adressen, Ordnerstrukturen,
  Kontoverbindungen oder E-Mails in Code, Tests, Doku oder Commit-Texten. Testdaten stammen aus `tests/helpers.py`.
- **Originale sind unantastbar:** NAS-Dateien und MBOX nur mit `rb` lesen. Jede neue Funktion braucht einen Test, der
  prüft, dass die Originale unverändert bleiben.
- **Vollständig lokal:** keine Cloud, keine KI, keine Telemetrie, keine Netzwerkzugriffe zur Laufzeit; Oberfläche nur
  auf `127.0.0.1`. Keine Inhalte oder Pfade in Logs oder Fehlermeldungen außer in der lokalen Datenbank.
- **Nichts Unsicheres endgültig ausschließen:** Klassifizierung ist vorläufig, nachvollziehbar (Regel, Begründung,
  Konfidenz, Zeitpunkt) und manuell korrigierbar. Manuelle Eingaben überschreibt kein Scan.
- **Steuerexport ohne interne Pfade, Kommentare und Konfidenzwerte** (Phase 4).
- **Schema nur über neue Migrationen** (`src/taxdocs/migrations/NNNN_*.sql`), nie alte ändern.
- **Qualität vor Merge:** `ruff check .` und `pytest` grün (Linux und Windows in der CI).
- Branch `claude/<thema>`, Pull Request, der Eigentümer merged. Phasen nacheinander; nach jeder Phase Zusammenfassung.
- **Standardregeln allgemein halten:** `default_rules.json` enthält nur allgemeine steuerliche Begriffe, keine Namen,
  Adressen, Nummern oder Aussteller des Eigentümers; solche Merkmale gehören in die lokale Datenbank (Immobilien, eigene Regeln).
