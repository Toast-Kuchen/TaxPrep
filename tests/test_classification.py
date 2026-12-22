"""Regelwerk, Klassifizierung, Immobilien- und Jahreszuordnung, Historie."""

import json

import pytest

from taxdocs.classification import engine, properties, rules
from taxdocs.classification import manual as man
from tests.helpers import add_document


@pytest.fixture(autouse=True)
def _defaults(conn):
    rules.sync_default_rules(conn)


def cat(conn, code):
    return conn.execute("SELECT id FROM tax_categories WHERE code=?", (code,)).fetchone()[0]


def run(conn, mode="all"):
    return engine.run_classification(conn, mode=mode)


def doc(conn, doc_id):
    return conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()


def assigns(conn, doc_id):
    return [dict(r) for r in conn.execute(
        "SELECT a.*, c.code FROM document_tax_assignments a LEFT JOIN tax_categories c ON c.id=a.category_id "
        "WHERE document_id=? ORDER BY a.id", (doc_id,))]


# ------------------------------------------------------------------ Standardregeln


def test_default_rules_are_valid_complete_and_idempotent(conn):
    defs = rules.load_default_definitions()
    assert len({d["key"] for d in defs}) == len(defs)
    cats = {r["code"] for r in conn.execute("SELECT code FROM tax_categories")}
    for d in defs:
        rules.validate(d["type"], d["pattern"], d.get("scope", "any"), d["weight"], d.get("effect", "category"),
                       1 if d.get("category") else None)
        assert d.get("category") is None or d["category"] in cats
    covered = {d["category"] for d in defs if d.get("category")}
    assert covered == cats                                   # jede der 19 Kategorien hat mindestens eine Regel
    again = rules.sync_default_rules(conn)
    assert again == {"added": 0, "updated": len(defs)} or again["added"] == 0
    assert conn.execute("SELECT COUNT(*) FROM classification_rules").fetchone()[0] == len(defs)


def test_user_changes_to_default_rules_survive_sync(conn):
    rid = conn.execute("SELECT id FROM classification_rules WHERE rule_key='est_spenden.zuwendung'").fetchone()[0]
    rules.save_rule(conn, rule_id=rid, name="Spenden (angepasst)", category_id=cat(conn, "est_spenden"),
                    ptype="keyword", pattern="spendenbescheinigung", scope="any", weight=0.5, effect="category")
    rules.sync_default_rules(conn)
    r = conn.execute("SELECT name, weight, user_modified FROM classification_rules WHERE id=?", (rid,)).fetchone()
    assert (r["name"], r["weight"], r["user_modified"]) == ("Spenden (angepasst)", 0.5, 1)
    rules.reset_default_rule(conn, rid)
    assert conn.execute("SELECT weight FROM classification_rules WHERE id=?", (rid,)).fetchone()[0] == 0.9


def test_rule_validation_and_management(conn):
    with pytest.raises(rules.InvalidRule):
        rules.save_rule(conn, rule_id=None, name="x", category_id=1, ptype="regex", pattern="(", scope="any", weight=0.5,
                        effect="category")
    with pytest.raises(rules.InvalidRule):
        rules.save_rule(conn, rule_id=None, name="x", category_id=None, ptype="keyword", pattern="a", scope="any",
                        weight=0.5, effect="category")
    with pytest.raises(rules.InvalidRule):
        rules.save_rule(conn, rule_id=None, name="x", category_id=1, ptype="keyword", pattern="a", scope="any",
                        weight=1.5, effect="category")
    own = rules.save_rule(conn, rule_id=None, name="Eigene", category_id=cat(conn, "est_spenden"), ptype="keyword",
                          pattern="tierheim", scope="any", weight=0.9, effect="category")
    default_id = conn.execute("SELECT id FROM classification_rules WHERE origin='default' LIMIT 1").fetchone()[0]
    assert rules.delete_rule(conn, default_id) is False          # Standardregeln nur deaktivierbar
    assert rules.delete_rule(conn, own) is True


# ------------------------------------------------------------------ Einstufung


def test_clear_documents_are_relevant_with_traceable_reason(conn):
    a = add_document(conn, "scan1.pdf", "Ausdruck der elektronischen Lohnsteuerbescheinigung für 2023\nArbeitgeber GmbH",
                     payment_date=None, document_date="2024-01-20")
    b = add_document(conn, "scan2.pdf", "Zuwendungsbestätigung\nSpendenbescheinigung für Beispiel e. V.",
                     service_period_start="2023-01-01", service_period_end="2023-12-31")
    s = run(conn)
    assert s.relevant == 2
    assert doc(conn, a)["classification_status"] == "relevant"
    assert assigns(conn, a)[0]["code"] == "est_arbeitslohn_werbungskosten"
    h = conn.execute("SELECT * FROM classification_history WHERE document_id=?", (b,)).fetchone()
    assert h["source"] == "manual" or h["source"] == "auto"
    assert "Zuwendungsbestätigung" in h["reason"] or "Zuwendung" in h["reason"]
    assert h["rule_id"] is not None and 0.75 <= h["confidence"] <= 1
    det = json.loads(h["details_json"])
    assert det["hits"] and det["year"]["years"] == [2023] and det["year"]["basis"] == "leistungszeitraum"
    assert doc(conn, b)["classified_at"]
    ys = [r["tax_year"] for r in assigns(conn, b)]
    assert ys == [2023] and conn.execute("SELECT COUNT(*) FROM tax_years WHERE year=2023").fetchone()[0] == 1


def test_acquisition_and_depreciation_are_never_relevant_without_review(conn):
    a = add_document(conn, "kv.pdf", "Notarieller Kaufvertrag über ein Grundstück\nGrunderwerbsteuerbescheid, Notarkosten")
    b = add_document(conn, "afa.pdf", "Kaufpreisaufteilung Gebäudeanteil, Abschreibung AfA Restnutzungsdauer")
    run(conn)
    for d in (a, b):
        r = doc(conn, d)
        assert r["classification_status"] == "potential"
        assert "abgrenzung" in r["review_flags"]


def test_negative_signals_apply_only_without_positive_ones(conn):
    news = add_document(conn, "n.html", "Newsletter: Neue Angebote im Frühjahr. Zum Abmelden hier klicken.",
                        sender="news@shop.example", sender_name="Shop Newsletter", subject="Dein Newsletter")
    news_weak = add_document(conn, "n2.html", "Newsletter: jetzt Spende sichern! Zum Abmelden hier klicken.",
                             sender="news@shop.example", sender_name="Shop Newsletter", subject="Dein Newsletter")
    logo = add_document(conn, "logo.png", "", extraction_status="empty", sender="a@b.example", subject="Hallo")
    img = add_document(conn, "image001.png", "", extraction_status="empty", sender="a@b.example", subject="Hallo")
    real = add_document(conn, "Zuwendungsbestätigung Verein.pdf",
                        "Zuwendungsbestätigung. Newsletter abbestellen unter shop.example", sender="news@shop.example",
                        sender_name="Newsletter Verein", subject="Newsletter")
    run(conn)
    assert doc(conn, news)["classification_status"] == "not_relevant" and assigns(conn, news) == []
    assert doc(conn, news_weak)["classification_status"] == "potential"   # schwaches Positivsignal: nie ausgeschlossen
    assert doc(conn, logo)["classification_status"] == "not_relevant"
    assert doc(conn, img)["classification_status"] == "not_relevant"
    assert doc(conn, real)["classification_status"] == "relevant"          # positiver Hinweis schlägt Werbung


def test_unclear_and_empty_documents_stay_unclassified_and_flagged(conn):
    plain = add_document(conn, "brief.pdf", "Liebe Grüße und bis bald, dein Freund. Kuchen am Sonntag.")
    nothing = add_document(conn, "scan.pdf", "", extraction_status="ocr_unavailable")
    weak = add_document(conn, "wetter.pdf", "Kurzer Hinweis zur Finanzierung der Feier")
    run(conn)
    assert doc(conn, plain)["classification_status"] == "unclassified"
    assert doc(conn, nothing)["classification_status"] == "unclassified"
    assert "kein_text" in doc(conn, nothing)["review_flags"]
    assert doc(conn, weak)["classification_status"] == "unclassified" and assigns(conn, weak) == []


def test_no_text_document_with_strong_filename_is_at_most_potential(conn):
    d = add_document(conn, "23-05-01 Finanzamt – Lohnsteuerbescheinigung.pdf", "", extraction_status="ocr_unavailable")
    run(conn)
    r = doc(conn, d)
    assert r["classification_status"] == "potential" and "kein_text" in r["review_flags"]


def test_ambiguous_category_goes_to_review(conn):
    d = add_document(conn, "abr.pdf", "Nebenkostenabrechnung für das Objekt\nBetriebskostenabrechnung 2022")
    run(conn)
    r = doc(conn, d)
    assert r["classification_status"] == "potential" and "kategorie_unsicher" in r["review_flags"]


# ------------------------------------------------------------------ Immobilien


def _two_properties(conn):
    a = properties.create_property(conn, "Haus A", "Beispielweg 12, 12345 Beispielstadt")
    b = properties.create_property(conn, "Haus B", "Musterstraße 7, 54321 Musterort")
    properties.add_key(conn, a, "address", "Beispielweg 12")
    properties.add_key(conn, a, "customer_no", "KD-4711")
    properties.add_key(conn, b, "address", "Musterstraße 7")
    properties.add_key(conn, b, "issuer", "Muster Hausverwaltung")
    properties.add_key(conn, a, "issuer", "Muster Hausverwaltung")
    return a, b


def test_property_assigned_by_address_and_number_with_spelling_variants(conn):
    a, b = _two_properties(conn)
    d1 = add_document(conn, "g1.pdf", "Grundsteuerbescheid 2024 für Beispielweg 12, 12345 Beispielstadt",
                      payment_date="2024-02-15")
    d2 = add_document(conn, "g2.pdf", "Grundsteuerbescheid für Musterstr. 7", payment_date="2024-02-15")
    d3 = add_document(conn, "g3.pdf", "Grundsteuerbescheid für Beispielweg 120", payment_date="2024-02-15")
    run(conn)
    assert assigns(conn, d1)[0]["property_id"] == a and assigns(conn, d1)[0]["property_confidence"] >= 0.8
    assert assigns(conn, d2)[0]["property_id"] == b
    assert assigns(conn, d3)[0]["property_id"] is None                      # Hausnummer 120 ≠ 12
    assert "immobilie_unklar" in doc(conn, d3)["review_flags"]
    assert doc(conn, d1)["classification_status"] == "relevant" and assigns(conn, d1)[0]["code"] == "vv_grundsteuer"


def test_issuer_alone_or_ambiguity_never_assign_a_property(conn):
    a, b = _two_properties(conn)
    only_issuer = add_document(conn, "h.pdf", "Muster Hausverwaltung GmbH\nHausgeldabrechnung 2023",
                               payment_date="2024-01-10")
    both = add_document(conn, "i.pdf", "Hausgeldabrechnung für Beispielweg 12 und Musterstraße 7",
                        payment_date="2024-01-10")
    run(conn)
    assert assigns(conn, only_issuer)[0]["property_id"] is None
    assert assigns(conn, both)[0]["property_id"] is None
    assert "immobilie_mehrdeutig" in doc(conn, both)["review_flags"]


def test_weak_keys_are_capped_below_high_confidence(conn):
    a = properties.create_property(conn, "Haus", "")
    properties.add_key(conn, a, "keyword", "Haus Linde")
    properties.add_key(conn, a, "path", "Linde")
    properties.add_key(conn, a, "issuer", "Verwaltung Eins")
    hay = properties.PropertyHaystack(text="haus linde verwaltung eins", paths="vermietung / linde", issuer="verwaltung eins")
    m = properties.match_properties(properties.list_keys(conn), hay)[0]
    assert not m.strong and m.confidence <= properties.WEAK_CAP < 0.8


def test_property_context_strengthens_rental_categories_only(conn):
    a, _ = _two_properties(conn)
    d = add_document(conn, "r.pdf", "Reparatur Heizung, Beispielweg 12, Kundennummer KD 4711", payment_date="2023-11-02")
    run(conn)
    r = assigns(conn, d)[0]
    assert r["code"] == "vv_reparaturen_instandhaltung" and r["property_id"] == a
    det = json.loads(conn.execute("SELECT details_json FROM classification_history WHERE document_id=?", (d,))
                     .fetchone()[0])
    assert det["context_boost"] is True and det["property"]["confidence"] >= 0.9


def test_property_key_validation(conn):
    a = properties.create_property(conn, "H")
    with pytest.raises(ValueError):
        properties.add_key(conn, a, "customer_no", "12")
    with pytest.raises(ValueError):
        properties.add_key(conn, a, "address", "Beispielweg")
    with pytest.raises(ValueError):
        properties.create_property(conn, "  ")
    assert properties.delete_property(conn, a) is True


def test_property_with_assignments_cannot_be_deleted(conn):
    a, _ = _two_properties(conn)
    add_document(conn, "g.pdf", "Grundsteuerbescheid Beispielweg 12", payment_date="2024-02-15")
    run(conn)
    assert properties.delete_property(conn, a) is False


# ------------------------------------------------------------------ Steuerjahr


def test_year_rules_and_separation_from_document_date(conn):
    paid_later = add_document(conn, "a.pdf", "Handwerkerrechnung Malerarbeiten, Arbeitskosten", document_date="2023-12-20",
                              invoice_date="2023-12-20", payment_date="2024-01-08")
    period = add_document(conn, "b.pdf", "Grundsteuerbescheid", document_date="2024-03-01",
                          service_period_start="2023-01-01", service_period_end="2023-12-31")
    multi = add_document(conn, "c.pdf", "Darlehensvertrag Tilgungsplan Zinsbescheinigung", document_date="2021-05-05",
                         service_period_start="2021-05-01", service_period_end="2031-04-30")
    only_doc_date = add_document(conn, "d.pdf", "Zinsbescheinigung Darlehen", document_date="2023-02-02")
    run(conn)
    assert [a["tax_year"] for a in assigns(conn, paid_later)] == [2024]
    assert assigns(conn, paid_later)[0]["year_basis"] == "zahlungsdatum"
    assert doc(conn, paid_later)["document_date"] == "2023-12-20"                # Dokumentdatum bleibt unberührt
    assert [a["tax_year"] for a in assigns(conn, period)] == [2023]
    assert [a["tax_year"] for a in assigns(conn, multi)] == [None]
    assert "jahr_mehrjaehrig" in doc(conn, multi)["review_flags"] and "jahr_unklar" in doc(conn, multi)["review_flags"]
    assert [a["tax_year"] for a in assigns(conn, only_doc_date)] == [None]       # nie erzwungen
    det = json.loads(conn.execute("SELECT details_json FROM classification_history WHERE document_id=?", (only_doc_date,))
                     .fetchone()[0])
    assert det["year"]["suggestion"] == 2023


def test_year_deviation_is_flagged(conn):
    d = add_document(conn, "x.pdf", "Grundsteuerbescheid", service_period_start="2023-01-01",
                     service_period_end="2023-12-31", payment_date="2024-02-01")
    run(conn)
    assert [a["tax_year"] for a in assigns(conn, d)] == [2024] and "jahr_abweichend" in doc(conn, d)["review_flags"]


# ------------------------------------------------------------------ Historie und Läufe


def test_history_only_on_change_and_rule_changes_are_traceable(conn):
    d = add_document(conn, "z.pdf", "Spendenbescheinigung Tierheim", service_period_start="2023-01-01",
                     service_period_end="2023-12-31")
    run(conn)
    run(conn)
    assert conn.execute("SELECT COUNT(*) FROM classification_history WHERE document_id=?", (d,)).fetchone()[0] == 1
    rid = conn.execute("SELECT id FROM classification_rules WHERE rule_key='est_spenden.zuwendung'").fetchone()[0]
    rules.set_enabled(conn, rid, False)
    rules.set_enabled(conn, conn.execute("SELECT id FROM classification_rules WHERE rule_key='est_spenden.spende'")
                      .fetchone()[0], False)
    run(conn)
    hist = man.history(conn, d)
    assert len(hist) == 2 and hist[0]["status"] != hist[1]["status"]
    assert hist[1]["rule_name"] == "Zuwendungsbestätigung"


def test_run_selects_only_read_and_unclassified_documents(conn):
    unread = add_document(conn, "u.pdf", "Spendenbescheinigung", extraction_status="pending")
    read = add_document(conn, "r.pdf", "Spendenbescheinigung 2")
    s = engine.run_classification(conn, mode="pending")
    assert s.total == 1 and doc(conn, unread)["classified_at"] is None and doc(conn, read)["classified_at"]
    assert engine.run_classification(conn, mode="pending").total == 0


def test_cancel_and_failure_isolation(conn, monkeypatch):
    ids = [add_document(conn, f"{i}.pdf", "Spendenbescheinigung") for i in range(4)]
    n = {"c": 0}

    def cancel():
        n["c"] += 1
        return n["c"] > 2

    s = engine.run_classification(conn, mode="all", cancel=cancel)
    assert s.status == "cancelled" and s.done == 2
    original = engine.decide

    def flaky(doc_, *a, **k):
        if doc_.id == ids[0]:
            raise RuntimeError("kaputt")
        return original(doc_, *a, **k)

    monkeypatch.setattr(engine, "decide", flaky)
    s2 = engine.run_classification(conn, mode="all")
    assert s2.failed == 1 and s2.done == 4
    assert conn.execute("SELECT COUNT(*) FROM processing_errors WHERE stage='classification'").fetchone()[0] == 1


# ------------------------------------------------------------------ manuelle Korrekturen


def test_manual_correction_survives_reclassification_and_keeps_history(conn):
    a, _ = _two_properties(conn)
    d = add_document(conn, "m.pdf", "Grundsteuerbescheid Beispielweg 12", payment_date="2024-02-15")
    run(conn)
    before = assigns(conn, d)[0]
    man.save_manual(conn, d, "relevant", [
        {"category_id": cat(conn, "vv_grundsteuer"), "tax_year": 2024, "property_id": a},
        {"category_id": cat(conn, "vv_grundsteuer"), "tax_year": 2025, "property_id": a, "note": "Folgejahr"}],
        comment="Bescheid gilt mehrere Jahre")
    r = doc(conn, d)
    assert r["manually_reviewed"] == 1 and r["internal_comment"] == "Bescheid gilt mehrere Jahre"
    assert [x["tax_year"] for x in assigns(conn, d)] == [2024, 2025] and {x["source"] for x in assigns(conn, d)} == {"manual"}
    # Regeländerung + Neulauf: manuelle Zuordnung bleibt, Lauf meldet das Dokument als übersprungen
    rules.set_enabled(conn, conn.execute("SELECT id FROM classification_rules WHERE rule_key='vv_grundsteuer.bescheid'")
                      .fetchone()[0], False)
    s = run(conn)
    assert s.skipped_manual == 1 and [x["tax_year"] for x in assigns(conn, d)] == [2024, 2025]
    last = man.history(conn, d)[0]
    assert last["source"] == "manual"
    assert json.loads(last["details_json"])["before"]["rows"][0]["source"] == "auto"
    assert before["source"] == "auto"


def test_manual_validation(conn):
    d = add_document(conn, "m.pdf", "irgendwas")
    with pytest.raises(man.ManualError):
        man.save_manual(conn, d, "relevant", [])
    with pytest.raises(man.ManualError):
        man.save_manual(conn, d, "relevant", [{"category_id": 9999, "tax_year": 2023}])
    with pytest.raises(man.ManualError):
        man.save_manual(conn, d, "relevant", [{"category_id": cat(conn, "est_spenden"), "tax_year": "abc"}])
    with pytest.raises(man.ManualError):
        man.save_manual(conn, d, "relevant", [{"category_id": cat(conn, "est_spenden"), "tax_year": 1899}])
    with pytest.raises(man.ManualError):
        man.save_manual(conn, d, "gut", [])
    assert doc(conn, d)["manually_reviewed"] == 0                              # nichts halb gespeichert


def test_accept_not_relevant_reset_and_comment(conn):
    d = add_document(conn, "s.pdf", "Spendenbescheinigung Tierheim", service_period_start="2023-01-01",
                     service_period_end="2023-12-31")
    weak = add_document(conn, "w.pdf", "Notiz zur Finanzierung")
    run(conn)
    man.set_comment(conn, d, "Original im Ordner Steuer")
    assert doc(conn, d)["manually_reviewed"] == 0                              # Kommentar allein genügt nicht
    man.accept_suggestion(conn, d)
    assert doc(conn, d)["manually_reviewed"] == 1 and {x["source"] for x in assigns(conn, d)} == {"manual"}
    with pytest.raises(man.ManualError):
        man.accept_suggestion(conn, weak)                                      # ohne Vorschlag nichts zu übernehmen
    man.mark_not_relevant(conn, weak)
    assert doc(conn, weak)["classification_status"] == "not_relevant" and assigns(conn, weak) == []
    assert man.reset_to_auto(conn, d) == "relevant"
    r = doc(conn, d)
    assert r["manually_reviewed"] == 0 and {x["source"] for x in assigns(conn, d)} == {"auto"}
    assert r["internal_comment"] == "Original im Ordner Steuer"


def test_bulk_actions(conn):
    a, _ = _two_properties(conn)
    g = [add_document(conn, f"g{i}.pdf", "Grundsteuerbescheid Muster Hausverwaltung", payment_date="2024-02-01")
         for i in range(2)]
    s = add_document(conn, "s.pdf", "Spendenbescheinigung", document_date="2023-03-03")
    run(conn)
    ok, skipped = man.bulk_set_property(conn, [*g, s], a)
    assert (ok, skipped) == (2, 1)
    assert all(assigns(conn, i)[0]["property_id"] == a and doc(conn, i)["manually_reviewed"] == 1 for i in g)
    ok, skipped = man.bulk_set_year(conn, [s], 2023)
    assert ok == 1 and assigns(conn, s)[0]["tax_year"] == 2023
    assert man.bulk_accept(conn, g) == (2, 0)
    assert doc(conn, g[0])["classification_status"] == "relevant"


def test_full_chain_leaves_originals_untouched_and_survives_rescan(conn, tmp_path, monkeypatch):
    """Scan → Lesen → Einstufen → manuelle Korrektur → erneuter Scan und Neueinstufung: Dateien bleiben unverändert,
    manuelle Eingaben bleiben erhalten."""
    import hashlib
    import os

    from taxdocs import ingest
    from taxdocs.extraction.pipeline import run_extraction
    from tests.helpers import INVOICE_LINES, text_pdf

    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    nas = tmp_path / "nas" / "Vermietung"
    nas.mkdir(parents=True)
    (nas / "Hausgeld.pdf").write_bytes(text_pdf([["Hausgeldabrechnung 2023", *INVOICE_LINES]]))
    (nas / "Spende.pdf").write_bytes(text_pdf([["Zuwendungsbestätigung", "Spendenbescheinigung"]]))

    def snap():
        out = {}
        for dp, _d, files in os.walk(tmp_path / "nas"):
            for f in files:
                p = os.path.join(dp, f)
                st = os.stat(p)
                out[p] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), st.st_mtime_ns, st.st_size)
        return out

    ingest.scan_nas(conn, tmp_path / "nas")
    before = snap()
    run_extraction(conn)
    s = run(conn)
    assert s.done == 2 and snap() == before
    spende = conn.execute("SELECT id FROM documents WHERE file_name='Spende.pdf'").fetchone()[0]
    man.save_manual(conn, spende, "relevant", [{"category_id": cat(conn, "est_spenden"), "tax_year": 2020}],
                    comment="von Hand")
    ingest.scan_nas(conn, tmp_path / "nas")                   # erneuter Scan
    run_extraction(conn, mode="all")                           # erneutes Lesen
    s2 = run(conn)                                             # Neueinstufung aller automatischen
    assert s2.skipped_manual == 1 and snap() == before
    row = conn.execute("SELECT manually_reviewed, internal_comment FROM documents WHERE id=?", (spende,)).fetchone()
    assert (row[0], row[1]) == (1, "von Hand")
    assert [(a["tax_year"], a["source"]) for a in assigns(conn, spende)] == [(2020, "manual")]
