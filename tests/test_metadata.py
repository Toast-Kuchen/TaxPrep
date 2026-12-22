"""Metadatenerkennung: Datumsformate, Zeiträume, Beträge, Dateinamen-Muster, Priorität."""

from datetime import date

from taxdocs.extraction.metadata import (
    DocumentContext,
    detect_metadata,
    find_amount,
    find_service_period,
    parse_amount,
    parse_date,
    parse_filename,
)
from tests.helpers import INVOICE_LINES


def test_parse_date_formats():
    assert parse_date("05.03.2024") == date(2024, 3, 5)
    assert parse_date("5.3.24") == date(2024, 3, 5)
    assert parse_date("5. März 2024") == date(2024, 3, 5)
    assert parse_date("5 Maerz 2024") == date(2024, 3, 5)
    assert parse_date("2024-03-05") == date(2024, 3, 5)
    assert parse_date("31.02.2024") is None          # ungültiges Datum
    assert parse_date("05.03.1850") is None          # unplausibles Jahr


def test_parse_amount_german_and_english():
    assert parse_amount("1.234,56") == 1234.56
    assert parse_amount("1,234.56") == 1234.56
    assert parse_amount("-12,30") == -12.30
    assert parse_amount("99,00") == 99.0


def test_amount_requires_a_label_and_prefers_total():
    text = "Zwischensumme 10,00 EUR\nNettobetrag 100,00 EUR\nGesamtbetrag 119,00 EUR\nSumme 5,00 EUR"
    assert find_amount(text)[:2] == (119.0, "EUR")
    assert find_amount("Irgendeine Zahl 12,34 und mehr Text") == (None, None, None)


def test_service_period_variants():
    assert find_service_period("Leistungszeitraum: 01.01. - 31.12.2023")[:2] == (date(2023, 1, 1), date(2023, 12, 31))
    assert find_service_period("Zeitraum: 01.12. - 31.01.2024")[:2] == (date(2023, 12, 1), date(2024, 1, 31))
    assert find_service_period("Abrechnungsjahr 2022")[:2] == (date(2022, 1, 1), date(2022, 12, 31))
    assert find_service_period("Leistungsdatum: 17.08.2023")[:2] == (date(2023, 8, 17), date(2023, 8, 17))
    assert find_service_period("kein Zeitraum hier") == (None, None, None)


def test_filename_pattern():
    f = parse_filename("23-11-05 Muster Versicherung AG – Beitragsrechnung.pdf")
    assert (f.doc_date, f.issuer, f.subject) == (date(2023, 11, 5), "Muster Versicherung AG", "Beitragsrechnung")
    assert parse_filename("2023-11-05 Stadtwerke Beispiel.pdf").issuer == "Stadtwerke Beispiel"
    assert parse_filename("20231105_scan.pdf").doc_date == date(2023, 11, 5)
    assert parse_filename("scan.pdf").doc_date is None
    assert parse_filename("99-99-99 x.pdf").doc_date is None


def test_full_detection_on_invoice_text():
    md = detect_metadata("\n".join(INVOICE_LINES))
    assert md.invoice_number == "RE-2024-0042"
    assert md.invoice_date == "2024-03-05" and md.document_date == "2024-03-05"
    assert (md.service_period_start, md.service_period_end) == ("2023-01-01", "2023-12-31")
    assert md.amount == 1234.56 and md.currency == "EUR"
    assert md.issuer == "Muster Hausverwaltung GmbH"
    assert md.document_kind == "rechnung"
    assert md.provenance["amount"].startswith("Label")


def test_priority_filename_before_text_and_email_as_fallback():
    ctx = DocumentContext(file_names=["24-01-10 Absender Muster – Brief.pdf"], email_date="2023-02-02T10:00:00")
    assert detect_metadata("Datum: 05.03.2024\nBrief", ctx).document_date == "2024-01-10"
    only_mail = DocumentContext(file_names=["scan.pdf"], email_sender_name='Beispiel Verwaltung',
                                email_date="2023-02-02T10:00:00")
    md = detect_metadata("kein Datum im Text", only_mail)
    assert md.document_date == "2023-02-02" and md.issuer == "Beispiel Verwaltung"
    assert md.provenance["document_date"] == "E-Mail-Datum"


def test_nothing_is_guessed_from_empty_text():
    md = detect_metadata("", DocumentContext(file_names=["scan.pdf"]))
    assert all(v is None for k, v in md.as_dict().items())
